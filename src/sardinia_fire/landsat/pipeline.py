"""Stage 4 workflow using only snapshot members for predictive products."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd

from sardinia_fire.catalog import read_table
from sardinia_fire.landsat import PROCESSING_VERSION
from sardinia_fire.landsat.config import COLLECTIONS
from sardinia_fire.landsat.features import (
    assert_compatible,
    composite,
    describe_patch,
    statistics,
    temporal_difference,
)
from sardinia_fire.landsat.processing import preprocess
from sardinia_fire.landsat.scenes import (
    SCENE_COLUMNS,
    search_windows,
    select_scenes,
    snapshot_targets,
    utc,
)
from sardinia_fire.landsat.spatial import Grid, cached_fetch, make_grid, write_raster

ASSET_COLUMNS = [
    "asset_id",
    "snapshot_id",
    "event_id",
    "scene_id",
    "window",
    "sensor",
    "product",
    "acquisition_time",
    "cutoff_time",
    "grid_id",
    "relative_path",
]


def targets(config):
    catalog = Path(config["paths"]["catalog"])
    snaps = read_table(catalog / "snapshots.parquet")
    if config.get("start"):
        snaps = snaps.loc[snaps.cutoff_utc.ge(utc(config["start"]))]
    if config.get("end"):
        snaps = snaps.loc[snaps.cutoff_utc.lt(utc(config["end"]) + pd.Timedelta(days=1))]
    if config.get("event_id"):
        snaps = snaps.loc[snaps.operational_event_id.eq(config["event_id"])]
    if config.get("horizon") is not None:
        snaps = snaps.loc[snaps.horizon_h.eq(config["horizon"])]
    event_order = snaps.sort_values(["created_at", "operational_event_id"])
    selected = event_order.operational_event_id.drop_duplicates().head(config["limit_events"])
    snaps = snaps.loc[snaps.operational_event_id.isin(selected)].sort_values(
        ["cutoff_utc", "snapshot_id"]
    )
    return snapshot_targets(
        snaps,
        read_table(catalog / "snapshot_detections.parquet"),
        read_table(catalog / "detections.parquet"),
        config["center"],
    )


def inventory(config, provider):
    target_table = targets(config)
    rows, coverage = [], []
    # ROI statistics are much smaller than the image patches. Cache within this
    # inventory across overlapping windows/snapshots on identical grids.
    quality_cache = {}
    for target in target_table.to_dict("records"):
        grid = make_grid(
            target["longitude"],
            target["latitude"],
            config["patch_size"],
            config["resolution"],
            config["crs"],
        )
        for window, start, end in search_windows(target, config):
            for sensor in config["sensors"]:
                for product in config["products"]:
                    collection = COLLECTIONS[f"L{sensor}_{product}"]
                    scenes = provider.search(
                        collection,
                        grid.geojson(),
                        start.isoformat(),
                        end.isoformat(),
                        config["max_scenes"],
                    )
                    coverage.append(
                        {
                            **target,
                            "window": window,
                            "sensor": sensor,
                            "product": product,
                            "candidate_count": len(scenes),
                            "mode": config["mode"],
                        }
                    )
                    for scene in scenes:
                        if scene["collection"] != collection or scene["product"] != product:
                            raise ValueError("Provider scene product mismatch")
                        key = (scene["scene_id"], grid.key)
                        if key not in quality_cache:
                            quality_cache[key] = provider.quality(scene, grid, config["quality"])
                        rows.append(
                            {
                                **scene,
                                **target,
                                **quality_cache[key],
                                "window": window,
                                "window_start": start,
                                "window_end": end,
                                "mode": config["mode"],
                                "grid_id": grid.key,
                                "grid_json": json.dumps(asdict(grid)),
                            }
                        )
    columns = list(
        dict.fromkeys(
            [
                *SCENE_COLUMNS,
                *target_table.columns,
                "window",
                "window_start",
                "window_end",
                "mode",
                "grid_id",
                "grid_json",
                "simulated",
                "quality_source",
                "availability_source",
                "product_generated",
            ]
        )
    )
    return (
        pd.DataFrame(rows, columns=columns),
        pd.DataFrame(
            coverage,
            columns=[
                *target_table.columns,
                "window",
                "sensor",
                "product",
                "candidate_count",
                "mode",
            ],
        ),
    )


def eligible_rows(selection, config):
    # Do not trust a persisted selected flag alone.
    checked = select_scenes(
        selection.drop(columns=[c for c in selection if c.startswith("selected")]), config
    )
    return checked.loc[checked.selected].to_dict("records")


def download(selection, config, provider):
    rows = eligible_rows(selection, config)
    unique = {(r["scene_id"], r["grid_id"]): r for r in rows}
    if rows and hasattr(provider, "initialize"):
        provider.initialize()

    def fetch(row):
        grid = Grid(**json.loads(row["grid_json"]))
        _, path = cached_fetch(
            provider, row, grid, config["paths"]["cache"], config["download_mode"]
        )
        return dict(scene_id=row["scene_id"], grid_id=grid.key, cache_path=str(path))

    with ThreadPoolExecutor(max_workers=config["workers"]) as pool:
        records = list(pool.map(fetch, unique.values()))
    return pd.DataFrame(records, columns=["scene_id", "grid_id", "cache_path"])


def save_processed(directory, processed, scene, grid):
    directory.mkdir(parents=True, exist_ok=True)
    metadata = {
        **scene,
        "processing_version": PROCESSING_VERSION,
        "crs": grid.crs,
        "resolution": grid.resolution,
        "dimensions": [grid.height, grid.width],
        "thermal_native_resolution_m": 100,
        "scaling": processed["scaling"],
        "units": processed["units"],
        "optical_valid_fraction": float(processed["optical_valid"].mean()),
        "thermal_valid_fraction": float(processed["thermal_valid"].mean()),
    }
    values, valid = processed["values"], processed["valid"]
    optical = {
        n: np.where(valid[n], values[n], np.nan)
        for n in ("blue", "green", "red", "nir", "swir1", "swir2")
    }
    thermal = {n: np.where(valid[n], values[n], np.nan) for n in valid if n.endswith("_k")}
    quality = {**processed["masks"], **{f"valid_{n}": mask for n, mask in valid.items()}}
    write_raster(directory / "optical.tif", optical, grid, metadata, processed["units"])
    write_raster(
        directory / ("lst.tif" if scene["product"] == "L2" else "bt.tif"),
        thermal,
        grid,
        metadata,
        processed["units"],
    )
    write_raster(directory / "quality.tif", quality, grid, metadata)
    # Evidence is scaled but not QA-filtered; preserve saturation and active-fire extremes.
    write_raster(
        directory / "evidence.tif",
        processed.get("evidence", values),
        grid,
        metadata,
        processed["units"],
    )
    arrays = {f"v_{n}": a for n, a in values.items()}
    arrays.update({f"m_{n}": a for n, a in valid.items()})
    arrays.update({f"q_{n}": a for n, a in processed["masks"].items()})
    np.savez_compressed(directory / "processed.npz", **arrays)
    (directory / "metadata.json").write_text(
        json.dumps(metadata, default=str, indent=2), encoding="utf-8"
    )


def preprocess_selected(selection, downloads, config, directory):
    assets = []
    paths = downloads.set_index(["scene_id", "grid_id"]).cache_path.to_dict()
    for row in eligible_rows(selection, config):
        assert_compatible(
            [row],
            row["cutoff_time"],
            config["availability_policy"],
            config["mode"] != "retrospective",
        )
        grid = Grid(**json.loads(row["grid_json"]))
        cache = Path(paths[(row["scene_id"], row["grid_id"])])
        with np.load(cache / "raw.npz", allow_pickle=False) as archive:
            result = preprocess({n: archive[n] for n in archive.files}, row, config["quality"])
        asset_id = sha256(
            json.dumps(
                [
                    row["snapshot_id"],
                    row["window"],
                    row["scene_id"],
                    grid.key,
                    config["mode"],
                    PROCESSING_VERSION,
                ]
            ).encode()
        ).hexdigest()
        row = {**row, "asset_id": asset_id}
        # Selection applies separately: non-selected modalities are retained as evidence
        # but do not enter model-ready rasters or derived features.
        for name in result["valid"]:
            selected = row["selected_thermal"] if name.endswith("_k") else row["selected_optical"]
            result["valid"][name] &= bool(selected)
        for modality in ("optical", "thermal"):
            result[f"{modality}_valid"] = np.logical_and.reduce(
                [
                    mask
                    for name, mask in result["valid"].items()
                    if name.endswith("_k") == (modality == "thermal")
                ]
            )
        if not (result["optical_valid"].any() or result["thermal_valid"].any()):
            continue
        save_processed(directory / asset_id, result, row, grid)
        assets.append(
            {
                **{k: row[k] for k in ASSET_COLUMNS if k != "relative_path"},
                "relative_path": asset_id,
            }
        )
    return pd.DataFrame(assets, columns=ASSET_COLUMNS)


def load_processed(directory):
    meta = json.loads((directory / "metadata.json").read_text(encoding="utf-8"))
    with np.load(directory / "processed.npz", allow_pickle=False) as arrays:
        result = {
            key: {n[2:]: arrays[n] for n in arrays.files if n.startswith(prefix)}
            for key, prefix in [("values", "v_"), ("valid", "m_"), ("masks", "q_")]
        }
    result["units"] = meta["units"]
    return result, meta, Grid(**json.loads(meta["grid_json"]))


def extract(assets, processed_root, directory, config):
    records, temporal_records = [], []
    for asset in assets.to_dict("records"):
        processed, meta, grid = load_processed(processed_root / asset["relative_path"])
        features, maps = describe_patch(
            processed, grid, json.loads(meta["firms_points_json"]), config
        )
        path = directory / asset["asset_id"]
        index_names = {"NDVI", "NDMI", "NBR", "NBR2", "EVI", "SAVI", "BSI", "MNDWI"}
        write_raster(
            path / "indices.tif",
            {n: a for n, a in maps.items() if n in index_names},
            grid,
            meta,
            dict.fromkeys(index_names, "dimensionless"),
        )
        write_raster(
            path / "anomalies.tif",
            {n: a for n, a in maps.items() if n not in index_names},
            grid,
            meta,
            {n: "K" if "_k_" in n and "robust_z" not in n else "dimensionless" for n in maps},
        )
        records.append(
            {
                **asset,
                "availability_proxy": meta["availability_proxy"],
                "simulated": meta.get("simulated", False),
                **features,
            }
        )
    # Compatible acquisitions are paired within the SAME snapshot and grid, never
    # using future scene identities or a different snapshot's center/membership.
    for _, group in assets.groupby(["snapshot_id", "window", "sensor", "product", "grid_id"]):
        group = group.sort_values(["acquisition_time", "scene_id"])
        loaded = [load_processed(processed_root / r.relative_path) for r in group.itertuples()]
        for earlier, later in zip(loaded, loaded[1:], strict=False):
            before, m0, _ = earlier
            after, m1, grid = later
            if utc(m0["acquisition_time"]) == utc(m1["acquisition_time"]):
                continue
            maps = temporal_difference(
                before,
                after,
                [m0, m1],
                m1["cutoff_time"],
                config["availability_policy"],
                config["mode"] != "retrospective",
            )
            pair = "pair_" + sha256((m0["asset_id"] + m1["asset_id"]).encode()).hexdigest()[:24]
            write_raster(
                directory / pair / "differences.tif",
                maps,
                grid,
                {
                    **m1,
                    "before_scene_id": m0["scene_id"],
                    "difference_sign": (
                        "indices_before_minus_after; thermal_swir_after_minus_before"
                    ),
                },
            )
            stats = {
                f"{name}_{k}": v
                for name, values in maps.items()
                for k, v in statistics(values).items()
            }
            temporal_records.append(
                dict(snapshot_id=m1["snapshot_id"], product_id=pair, kind="difference", **stats)
            )
        if config["strategy"] in {"median", "climatology"} and loaded:
            metadata = [m for _, m, _ in loaded]
            climate = config["strategy"] == "climatology"
            maps, counts = composite(
                [p for p, _, _ in loaded],
                metadata,
                metadata[0]["cutoff_time"],
                config["min_climatology_scenes"] if climate else 1,
                climate,
                config["availability_policy"],
                config["mode"] != "retrospective",
            )
            key = "composite_" + sha256("|".join(group.asset_id).encode()).hexdigest()[:24]
            meta = {
                **metadata[0],
                "scene_ids": [m["scene_id"] for m in metadata],
                "acquisition_times": [m["acquisition_time"] for m in metadata],
                "strategy": config["strategy"],
            }
            write_raster(directory / key / "composite.tif", maps, loaded[0][2], meta)
            write_raster(directory / key / "support.tif", counts, loaded[0][2], meta)
            temporal_records.append(
                dict(snapshot_id=meta["snapshot_id"], product_id=key, kind=config["strategy"])
            )
    return (
        pd.DataFrame(records) if records else pd.DataFrame(columns=ASSET_COLUMNS),
        pd.DataFrame(
            temporal_records,
            columns=None if temporal_records else ["snapshot_id", "product_id", "kind"],
        ),
    )
