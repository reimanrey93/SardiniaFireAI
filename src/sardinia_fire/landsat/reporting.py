"""Metadata/ROI-only availability audit and explicit-date QC figures."""

import json
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

from sardinia_fire.catalog import read_table
from sardinia_fire.landsat.spatial import read_raster, validate_raster

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


def availability_audit(selection, coverage, config, directory):
    directory.mkdir(parents=True, exist_ok=True)
    keys = ["snapshot_id", "window", "sensor", "product"]
    selected = selection.loc[selection.selected]
    counts = selected.groupby(keys).size().rename("selected_scenes").reset_index()
    table = coverage.merge(counts, on=keys, how="left")
    table["selected_scenes"] = table.selected_scenes.fillna(0).astype(int)
    table["no_usable_landsat"] = table.selected_scenes.eq(0)
    table["year"] = pd.to_datetime(table.cutoff_time, utc=True).dt.year
    table["month"] = pd.to_datetime(table.cutoff_time, utc=True).dt.month
    for column in ("optical_valid_fraction", "thermal_valid_fraction", "cloud_cover", "age_days"):
        means = selected.groupby(keys)[column].mean().rename(column).reset_index()
        table = table.merge(means, on=keys, how="left")
    table["estimated_selected_bytes"] = table.selected_scenes * config["patch_size"] ** 2 * 4 * 40
    # Evaluation-only join: final sizes/association quality NEVER influence selection/grids.
    catalog = Path(config["paths"]["catalog"])
    required = ["snapshot_detections", "event_detections", "labels", "associations"]
    if all((catalog / f"{name}.parquet").exists() for name in required):
        membership, event_members, labels, associations = (
            read_table(catalog / f"{name}.parquet") for name in required
        )
        links = membership.merge(event_members[["detection_id", "event_id"]], on="detection_id")
        links = links.dropna(subset=["event_id"])[["snapshot_id", "event_id"]].drop_duplicates()
        ambiguous = links.groupby("snapshot_id").event_id.nunique().gt(1)
        unique = links.loc[~links.snapshot_id.map(ambiguous)].copy()
        unique = unique.merge(labels[["event_id", "burned_area_ha"]], on="event_id", how="left")
        quality = associations.groupby("event_id").high_quality.any()
        unique["association_quality"] = (
            unique.event_id.map(quality)
            .map({True: "high", False: "review"})
            .fillna("unmatched_unknown")
        )
        table = table.merge(
            unique[["snapshot_id", "burned_area_ha", "association_quality"]],
            on="snapshot_id",
            how="left",
        )
        table["association_quality"] = table.association_quality.fillna("ambiguous_or_unknown")
        table["final_size_class_ha"] = pd.cut(
            table.burned_area_ha,
            [0, 1, 10, 100, 1000, np.inf],
            labels=["0-1", "1-10", "10-100", "100-1000", ">1000"],
        )
    else:
        table["association_quality"] = "not_supplied"
        table["final_size_class_ha"] = "unknown"
    table.to_parquet(directory / "availability.parquet", index=False)
    table.to_csv(directory / "availability.csv", index=False)
    summary = []
    for dimension in (
        "year",
        "month",
        "sensor",
        "event_id",
        "horizon_h",
        "window",
        "final_size_class_ha",
        "association_quality",
    ):
        grouped = (
            table.groupby(dimension, observed=True, dropna=False)
            .agg(
                event_count=("event_id", "nunique"),
                snapshots=("snapshot_id", "nunique"),
                candidate_scenes=("candidate_count", "sum"),
                selected_scenes=("selected_scenes", "sum"),
                unavailable_fraction=("no_usable_landsat", "mean"),
                optical_fraction=("optical_valid_fraction", "mean"),
                thermal_fraction=("thermal_valid_fraction", "mean"),
                mean_age_days=("age_days", "mean"),
                cloud_cover_mean=("cloud_cover", "mean"),
                estimated_bytes=("estimated_selected_bytes", "sum"),
            )
            .reset_index()
        )
        grouped.to_csv(directory / f"by_{dimension}.csv", index=False)
        summary += [f"## {dimension}", "", "```text", grouped.to_string(index=False), "```", ""]
    events_with_any = table.groupby("event_id").selected_scenes.sum().gt(0)
    totals = dict(
        events=len(events_with_any),
        events_usable=int(events_with_any.sum()),
        fraction_events_without_usable_landsat=float((~events_with_any).mean())
        if len(events_with_any)
        else None,
        mode=config["mode"],
        simulated=bool(selection.get("simulated", pd.Series(dtype=bool)).any()),
        availability_policy=config["availability_policy"],
        storage_estimate="uncompressed float32 products; duplicated windows counted",
    )
    (directory / "summary.json").write_text(json.dumps(totals, indent=2), encoding="utf-8")
    header = [
        "# Landsat availability audit",
        "",
        json.dumps(totals),
        "",
        "ROI QA statistics only: no complete patch download required.",
        "Unknown publication time is not verified historical availability.",
        "Counts are associations, not unique scenes across overlapping windows.",
        "",
    ]
    (directory / "audit.md").write_text("\n".join(header + summary), encoding="utf-8")
    return table


def visualize_assets(assets, processed_root, features_root, directory):
    directory.mkdir(parents=True, exist_ok=True)
    sequence = []
    for row in assets.to_dict("records"):
        base = processed_root / row["relative_path"]
        meta = json.loads((base / "metadata.json").read_text(encoding="utf-8"))
        optical = read_raster(base / "optical.tif")
        thermal = read_raster(base / ("lst.tif" if row["product"] == "L2" else "bt.tif"))
        quality = read_raster(base / "quality.tif")
        extra = features_root / row["asset_id"]
        indices = read_raster(extra / "indices.tif")
        anomalies = read_raster(extra / "anomalies.tif")
        panels = {
            "RGB": np.clip(
                np.stack([optical[n] for n in ("red", "green", "blue")], -1) / 0.4, 0, 1
            ),
            "SWIR-NIR-RED": np.clip(
                np.stack([optical[n] for n in ("swir2", "nir", "red")], -1) / 0.6, 0, 1
            ),
            **thermal,
            **{n: indices[n] for n in ("NDVI", "NDMI", "NBR")},
            "clear QA": quality["clear"],
            **{n: a for n, a in anomalies.items() if n.endswith("environment_delta")},
        }
        fig, axes = plt.subplots(3, 4, figsize=(16, 11))
        grid = json.loads(meta["grid_json"])
        from pyproj import Transformer

        transform = Transformer.from_crs(4326, grid["crs"], always_xy=True)
        firms = [transform.transform(*p) for p in json.loads(meta["firms_points_json"])]
        extent = [
            grid["left"],
            grid["left"] + grid["width"] * grid["resolution"],
            grid["top"] - grid["height"] * grid["resolution"],
            grid["top"],
        ]
        for ax, (name, value) in zip(axes.ravel(), panels.items(), strict=False):
            shown = ax.imshow(
                value, extent=extent, origin="upper", cmap="inferno" if "_k" in name else "viridis"
            )
            if value.ndim == 2:
                fig.colorbar(shown, ax=ax, fraction=0.046)
            if firms:
                ax.scatter(*zip(*firms, strict=True), s=10, facecolors="none", edgecolors="cyan")
            ax.set_title(f"{name} {'K' if '_k' in name else ''}")
            ax.ticklabel_format(style="plain", useOffset=False)
        for ax in axes.ravel()[len(panels) :]:
            ax.axis("off")
        fig.suptitle(
            f"{row['scene_id']}\nAcquired {meta['acquisition_time']} | "
            f"{meta['mode']} cutoff {meta['cutoff_time']} | {grid['resolution']} m pixels\n"
            f"Optical valid {meta['optical_valid_fraction']:.1%}; "
            f"thermal valid {meta['thermal_valid_fraction']:.1%}"
        )
        fig.tight_layout()
        name = row["asset_id"] + ".png"
        fig.savefig(directory / name, dpi=120)
        plt.close(fig)
        sequence.append(
            dict(
                event_id=row["event_id"],
                acquisition_time=meta["acquisition_time"],
                scene_id=row["scene_id"],
                image=name,
            )
        )
    pd.DataFrame(
        sequence, columns=["event_id", "acquisition_time", "scene_id", "image"]
    ).sort_values(["event_id", "acquisition_time", "scene_id"]).to_csv(
        directory / "sequence.csv", index=False
    )


def validate_outputs(root):
    from sardinia_fire.catalog import file_hash

    verified = []
    # Opening explicit paths propagates access errors; glob can silently omit
    # unreadable directories and used to accept incomplete runs.
    required = ("inventory", "select", "audit", "download", "preprocess", "features", "visualize")
    for stage in required:
        manifest_path = Path(root) / stage / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not manifest.get("files"):
            raise ValueError(f"Empty Landsat stage manifest: {stage}")
        for name, digest in manifest["files"].items():
            path = manifest_path.parent / name
            if file_hash(path) != digest:
                raise ValueError(f"Checksum mismatch: {path.name}")
            if path.suffix == ".tif":
                validate_raster(path)
            elif path.suffix == ".parquet":
                pd.read_parquet(path)  # Decode the table, not just its footer.
            verified.append(str(path))
    if not verified:
        raise ValueError("No completed Landsat artifacts to validate")
    return verified
