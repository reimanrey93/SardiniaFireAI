"""Independently check completed real Landsat patches and plot thermal/time evidence.

No network access. Refuses simulated or empty runs and an existing output folder.
The adapter/CLI remain responsible for acquisition, selection and processing.
"""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from matplotlib.ticker import MaxNLocator
from pyproj import Transformer

from sardinia_fire.landsat.reporting import validate_outputs


def ratio(top, bottom):
    result = np.full(top.shape, np.nan, dtype=float)
    valid = np.isfinite(top) & np.isfinite(bottom) & (np.abs(bottom) > 1e-12)
    np.divide(top, bottom, out=result, where=valid)
    return result


def read_bands(path):
    with rasterio.open(path) as ds:
        return dict(zip(ds.descriptions, ds.read().astype(float), strict=True))


def independent_validity(raw, metadata, quality):
    """Reconstruct per-band masks from downloaded QA, independently of preprocessing."""
    qa_raw, sat_raw = raw["QA_PIXEL"], raw["QA_RADSAT"]
    known = np.isfinite(qa_raw) & np.isfinite(sat_raw) & (qa_raw >= 0) & (sat_raw >= 0)
    qa = np.where(known, qa_raw, 1).astype(np.uint16)
    sat = np.where(known, sat_raw, 0).astype(np.uint16)
    clear = known & ((qa & 63) == 0) & ((sat & 2048) == 0)
    if quality["mask_water"]:
        clear &= (qa & 128) == 0
    aerosol_ok = np.ones(clear.shape, dtype=bool)
    if metadata["product"] == "L2":
        aerosol_raw = raw["SR_QA_AEROSOL"]
        aerosol_known = np.isfinite(aerosol_raw) & (aerosol_raw >= 0)
        aerosol = np.where(aerosol_known, aerosol_raw, 1).astype(np.uint16)
        aerosol_ok = (
            aerosol_known & ((aerosol & 1) == 0)
            & (((aerosol >> 6) & 3) <= quality["max_aerosol_level"])
        )
    masks = {}
    for band, name in enumerate(("blue", "green", "red", "nir", "swir1", "swir2"), 2):
        dn = raw[f"SR_B{band}" if metadata["product"] == "L2" else f"B{band}"]
        mask = clear & aerosol_ok & np.isfinite(dn) & bool(metadata["selected_optical"])
        if metadata["product"] == "L2":
            mask &= dn > 0
        if quality["exclude_saturated"]:
            mask &= (sat & (1 << (band - 1))) == 0
        masks[name] = mask
    if metadata["product"] == "L2":
        masks["lst_k"] = (
            clear & bool(metadata["selected_thermal"])
            & (metadata["processing_level"] == "L2SP")
            & np.isfinite(raw["ST_B10"]) & (raw["ST_B10"] > 0)
        )
        for name, factor, threshold, lower in (
            ("ST_QA", 0.01, quality["max_st_qa_k"], False),
            ("ST_CDIST", 0.01, quality["min_cloud_distance_km"], True),
            ("ST_EMIS", 0.0001, quality["min_emissivity"], True),
            ("ST_EMSD", 0.0001, quality["max_emissivity_sd"], False),
        ):
            values = raw[name].astype(float) * factor
            masks["lst_k"] &= np.isfinite(values) & (raw[name] >= 0)
            masks["lst_k"] &= values >= threshold if lower else values <= threshold
    else:
        for band in (10, 11):
            values = raw[f"B{band}"]
            masks[f"bt_b{band}_k"] = (
                clear & np.isfinite(values) & (values > 0) & bool(metadata["selected_thermal"])
            )
    return masks


def validate_real(root, output):
    root, output = Path(root), Path(output)
    validate_outputs(root)
    assets = pd.read_parquet(root / "preprocess/assets.parquet")
    if assets.empty:
        raise ValueError("No real assets to validate")
    scenes = pd.read_parquet(root / "inventory/scenes.parquet")
    if scenes.simulated.isna().any() or scenes.simulated.any():
        raise ValueError("Real validation rejects simulated or unverified provenance")
    downloads = pd.read_parquet(root / "download/downloads.parquet")
    config = json.loads((root / "preprocess/run.json").read_text())["config"]
    selection = pd.read_parquet(root / "select/selection.parquet")
    snapshots = pd.read_parquet(Path(config["paths"]["catalog"]) / "snapshots.parquet")
    key_columns = ["snapshot_id", "window", "scene_id", "grid_id"]
    assert not assets.duplicated(key_columns).any()
    selected = selection.loc[selection.selected]
    assert set(map(tuple, assets[key_columns].values)) <= set(
        map(tuple, selected[key_columns].values)
    )
    cache = downloads.set_index(["scene_id", "grid_id"]).cache_path.to_dict()
    output.mkdir(parents=True, exist_ok=False)
    records = []
    for row in assets.to_dict("records"):
        folder = root / "preprocess" / row["relative_path"]
        metadata = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
        if metadata.get("simulated") is not False:
            raise ValueError("Missing real provenance on asset")
        selected_row = selected.loc[
            (selected[key_columns] == pd.Series({k: row[k] for k in key_columns})).all(axis=1)
        ]
        assert len(selected_row) == 1
        for key in (*key_columns, "event_id"):
            assert metadata[key] == row[key] == selected_row.iloc[0][key]
        snapshot = snapshots.loc[snapshots.snapshot_id.eq(row["snapshot_id"])]
        assert len(snapshot) == 1
        assert snapshot.iloc[0].operational_event_id == row["event_id"]
        assert pd.Timestamp(snapshot.iloc[0].cutoff_utc) == pd.Timestamp(metadata["cutoff_time"])
        assert pd.Timestamp(metadata["acquisition_time"]) == pd.Timestamp(row["acquisition_time"])
        assert metadata["scene_id"] in set(scenes.scene_id)
        assert pd.Timestamp(metadata["acquisition_time"]) <= pd.Timestamp(metadata["cutoff_time"])
        optical = read_bands(folder / "optical.tif")
        thermal = read_bands(folder / ("lst.tif" if row["product"] == "L2" else "bt.tif"))
        indices_path = root / "features" / row["asset_id"] / "indices.tif"
        indices = read_bands(indices_path)
        with rasterio.open(folder / "optical.tif") as reference:
            geometry = reference.crs, reference.transform, reference.shape
            assert reference.crs.to_epsg() == 32632
            assert reference.shape == (64, 64)
            assert reference.res == (30, 30)
        for path in [
            *folder.glob("*.tif"),
            indices_path,
            root / "features" / row["asset_id"] / "anomalies.tif",
        ]:
            with rasterio.open(path) as ds:
                assert (ds.crs, ds.transform, ds.shape) == geometry
                assert np.isnan(ds.nodata)
        b, g, r, n, s1, s2 = (optical[k] for k in ("blue", "green", "red", "nir", "swir1", "swir2"))
        expected = dict(
            NDVI=ratio(n - r, n + r),
            NDMI=ratio(n - s1, n + s1),
            NBR=ratio(n - s2, n + s2),
            NBR2=ratio(s1 - s2, s1 + s2),
            EVI=2.5 * ratio(n - r, n + 6 * r - 7.5 * b + 1),
            SAVI=1.5 * ratio(n - r, n + r + 0.5),
            BSI=ratio(s1 + r - n - b, s1 + r + n + b),
            MNDWI=ratio(g - s1, g + s1),
        )
        errors = {}
        for name, values in expected.items():
            # Input GeoTIFF reflectances are float32; indices used float64 in memory.
            np.testing.assert_allclose(
                indices[name], values, rtol=2e-5, atol=2e-6, equal_nan=True, err_msg=name
            )
            delta = np.abs(indices[name] - values)
            errors[name] = float(np.nanmax(delta)) if np.isfinite(delta).any() else None
        band_stats = {}
        with np.load(Path(cache[row["scene_id"], row["grid_id"]]) / "raw.npz") as raw:
            for name, values in {**optical, **thermal}.items():
                rule = metadata["scaling"][name]
                factor, offset = (
                    (0.00341802, 149.0)
                    if name == "lst_k"
                    else (0.0000275, -0.2)
                    if row["product"] == "L2"
                    else (1.0, 0.0)
                )
                assert (rule["factor"], rule["offset"]) == (factor, offset)
                # Compare against downloaded, already resampled DN, not nearest evidence.
                original = raw[rule["source_band"]].astype(float)
                converted = original * rule["factor"] + rule["offset"]
                valid = np.isfinite(values)
                np.testing.assert_allclose(values[valid], converted[valid], rtol=1e-6, atol=2e-5)
                band_stats[name] = dict(
                    valid_pixels=int(valid.sum()),
                    valid_fraction=float(valid.mean()),
                    minimum=float(values[valid].min()) if valid.any() else None,
                    maximum=float(values[valid].max()) if valid.any() else None,
                )
            qa, sat = raw["QA_PIXEL"], raw["QA_RADSAT"]
            known = np.isfinite(qa) & np.isfinite(sat) & (qa >= 0) & (sat >= 0)
            qa = np.where(known, qa, 1).astype(int)
            sat = np.where(known, sat, 0).astype(int)
            clear = known & ((qa & 63) == 0) & ((sat & 2048) == 0)
            if config["quality"]["mask_water"]:
                clear &= (qa & 128) == 0
            quality = read_bands(folder / "quality.tif")
            np.testing.assert_array_equal(quality["clear"], clear)
            assert not quality["thermal_saturation_known"].any()
            expected_masks = independent_validity(raw, metadata, config["quality"])
            for name, values in {**optical, **thermal}.items():
                np.testing.assert_array_equal(np.isfinite(values), expected_masks[name])
                np.testing.assert_array_equal(quality["valid_" + name], expected_masks[name])
                assert metadata["units"][name] == (
                    "K" if name.endswith("_k") else
                    "surface_reflectance" if row["product"] == "L2" else "toa_reflectance"
                )
            if row["product"] == "L2":
                with np.load(folder / "processed.npz") as processed:
                    for name, factor in {
                        "ST_QA": 0.01,
                        "ST_CDIST": 0.01,
                        "ST_EMIS": 0.0001,
                        "ST_EMSD": 0.0001,
                    }.items():
                        np.testing.assert_allclose(
                            processed["v_" + name],
                            np.where(
                                np.isfinite(raw[name]) & (raw[name] >= 0)
                                & (metadata["processing_level"] == "L2SP"),
                                raw[name].astype(float) * factor,
                                np.nan,
                            ),
                            rtol=1e-6,
                            atol=1e-6,
                            equal_nan=True,
                        )
        optical_valid = np.logical_and.reduce([np.isfinite(a) for a in optical.values()])
        thermal_valid = np.logical_and.reduce([np.isfinite(a) for a in thermal.values()])
        assert abs(optical_valid.mean() - metadata["optical_valid_fraction"]) < 1e-9
        assert abs(thermal_valid.mean() - metadata["thermal_valid_fraction"]) < 1e-9
        label = (
            f"{row['event_id']} | L{row['sensor']} {row['product']}\n"
            f"{row['scene_id']}\n{metadata['acquisition_time']}"
        )
        grid = json.loads(metadata["grid_json"])
        transform = Transformer.from_crs(4326, grid["crs"], always_xy=True)
        points = np.array(
            [transform.transform(*p) for p in json.loads(metadata["firms_points_json"])]
        )
        xx, yy = np.meshgrid(
            grid["left"] + (np.arange(64) + 0.5) * 30, grid["top"] - (np.arange(64) + 0.5) * 30
        )
        distance = np.min(
            np.hypot(xx[..., None] - points[:, 0], yy[..., None] - points[:, 1]), axis=-1
        )
        ring = (distance > config["ring_inner_m"]) & (distance <= config["ring_outer_m"])
        anomaly_maps = read_bands(root / "features" / row["asset_id"] / "anomalies.tif")
        for name, values in {**thermal, "swir1": s1, "swir2": s2}.items():
            background = values[ring & np.isfinite(values)]
            delta = np.full(values.shape, np.nan)
            if len(background) >= config["min_reference_pixels"]:
                delta = values - np.median(background)
            np.testing.assert_allclose(
                anomaly_maps[name + "_environment_delta"],
                delta,
                rtol=1e-4,
                atol=4e-5,
                equal_nan=True,
            )
        extent = [grid["left"], grid["left"] + 1920, grid["top"] - 1920, grid["top"]]
        inside = (
            (points[:, 0] >= extent[0])
            & (points[:, 0] < extent[1])
            & (points[:, 1] > extent[2])
            & (points[:, 1] <= extent[3])
        )
        panels = {
            "RGB (reflectance / 0.4)": np.clip(np.stack([r, g, b], -1) / 0.4, 0, 1),
            "SWIR2-NIR-RED (/ 0.6)": np.clip(np.stack([s2, n, r], -1) / 0.6, 0, 1),
            **thermal,
            **{k: indices[k] for k in ("NDVI", "NBR", "NDMI")},
            "Clear QA (0/1)": quality["clear"],
            "Optical valid (0/1)": optical_valid,
            "Thermal valid (0/1)": thermal_valid,
            **{
                k: a
                for k, a in anomaly_maps.items()
                if k.endswith("_environment_delta") and k.startswith("lst_k")
            },
        }
        fig, axes = plt.subplots(3, 4, figsize=(16, 12))
        for ax, (name, values) in zip(axes.flat, panels.items(), strict=False):
            kwargs = dict(vmin=0, vmax=1) if "(0/1)" in name else {}
            shown = ax.imshow(
                values,
                extent=extent,
                origin="upper",
                cmap="inferno" if "_k" in name else "viridis",
                **kwargs,
            )
            if values.ndim == 2:
                fig.colorbar(shown, ax=ax, fraction=0.046)
            ax.scatter(points[:, 0], points[:, 1], s=20, facecolors="none", edgecolors="cyan")
            ax.set(xlim=extent[:2], ylim=extent[2:], title=name + (" (K)" if "_k" in name else ""))
            ax.xaxis.set_major_locator(MaxNLocator(3))
            ax.yaxis.set_major_locator(MaxNLocator(3))
            ax.ticklabel_format(style="plain", useOffset=False)
            ax.tick_params(labelsize=8)
        for ax in list(axes.flat)[len(panels) :]:
            ax.axis("off")
        fig.suptitle(
            label + f"\nEPSG:32632, metres | FIRMS inside patch: {inside.sum()}/{len(points)}"
            f" | optical {optical_valid.mean():.1%}, thermal {thermal_valid.mean():.1%}"
        )
        fig.tight_layout(rect=(0, 0, 1, 0.91))
        fig.savefig(output / f"{row['asset_id']}-overview.png", dpi=140)
        plt.close(fig)
        fig, ax = plt.subplots(figsize=(9, 5))
        for name, values in thermal.items():
            finite = values[np.isfinite(values)]
            if finite.size:
                ax.hist(finite, bins=35, alpha=0.55, label=name)
        ax.set(xlabel="Temperature (K)", ylabel="Valid resampled pixels (30 m)", title=label)
        ax.legend()
        fig.tight_layout()
        fig.savefig(output / f"{row['asset_id']}-histogram.png", dpi=140)
        plt.close(fig)
        records.append(
            dict(
                **row,
                band_stats=band_stats,
                index_max_absolute_error=errors,
                spatial_alignment=True,
                scales_checked=True,
                qa_checked=True,
                anomalies_checked=True,
                firms_points_inside_patch=int(inside.sum()),
                firms_points_total=len(points),
                ring_pixels=int(ring.sum()),
                optical_valid_fraction=float(optical_valid.mean()),
                thermal_valid_fraction=float(thermal_valid.mean()),
            )
        )
    fig, ax = plt.subplots(figsize=(11, 5))
    labels = []
    for i, ((sensor, product), group) in enumerate(selection.groupby(["sensor", "product"])):
        labels.append(f"L{sensor} {product}")
        acquired = pd.to_datetime(group.acquisition_time, utc=True)
        ax.scatter(
            acquired, np.full(len(group), i), c=group.selected.map({True: "green", False: "gray"})
        )
    ax.set_yticks(range(len(labels)), labels)
    ax.axvline(
        pd.to_datetime(selection.cutoff_time.iloc[0], utc=True),
        color="red",
        label="FIRMS snapshot cutoff (not ignition time)",
    )
    ax.set_title(
        f"{selection.event_id.iloc[0]} | acquisitions UTC\nGreen: selected; gray: other candidates"
    )
    ax.legend()
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(output / "timeline.png", dpi=140)
    plt.close(fig)
    report = dict(
        real_assets=len(records),
        assets=records,
        limitations=[
            "Acquisition proxy, not operational historical availability",
            "Thermal samples resampled from native resolution",
            "Scaling check starts from downloaded resampled input",
        ],
    )
    (output / "independent-validation.json").write_text(
        json.dumps(report, indent=2, default=str), encoding="utf-8"
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    result = validate_real(args.run_root, args.output)
    print(f"Independently checked {result['real_assets']} real assets")
