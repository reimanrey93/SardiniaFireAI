"""Validated Landsat configuration, separate from historical experiments."""

import copy
import os
from pathlib import Path

import yaml

COLLECTIONS = {
    f"L{sensor}_{product}": f"LANDSAT/LC0{sensor}/C02/T1_{product}"
    for sensor in (8, 9)
    for product in ("L2", "TOA")
}
OPTICAL = {
    f"SR_B{i}": name
    for i, name in zip(range(2, 8), ("blue", "green", "red", "nir", "swir1", "swir2"), strict=True)
}
AUXILIARY = {
    "ST_QA": (0.01, "K"),
    "ST_CDIST": (0.01, "km"),
    "ST_EMIS": (0.0001, "dimensionless"),
    "ST_EMSD": (0.0001, "dimensionless"),
}
L2_BANDS = [*OPTICAL, "ST_B10", *AUXILIARY, "QA_PIXEL", "QA_RADSAT", "SR_QA_AEROSOL"]
TOA_BANDS = ["B2", "B3", "B4", "B5", "B6", "B7", "B10", "B11", "QA_PIXEL", "QA_RADSAT"]
DEFAULTS = dict(
    mode="early",
    strategy="latest",
    availability_policy="verified",
    pre_days=[7, 15, 30, 60, 90],
    post_windows=[[1, 7], [8, 15], [16, 30], [31, 60]],
    sensors=[8, 9],
    products=["L2", "TOA"],
    patch_size=128,
    resolution=30,
    crs="EPSG:32632",
    center="snapshot_centroid",
    workers=1,
    limit_events=2,
    max_scenes=200,
    min_valid_fraction=0.5,
    min_climatology_scenes=5,
    climatology_years=5,
    climatology_doy_tolerance=30,
    start=None,
    end=None,
    event_id=None,
    horizon=None,
    download_mode="direct",
    ring_inner_m=300,
    ring_outer_m=1500,
    min_reference_pixels=20,
    quality=dict(
        mask_water=False,
        exclude_saturated=True,
        max_st_qa_k=5.0,
        min_cloud_distance_km=1.0,
        min_emissivity=0.6,
        max_emissivity_sd=0.05,
        max_aerosol_level=3,
    ),
    provider=dict(
        kind="gee",
        project=None,
        retries=3,
        min_interval_s=1.0,
        max_requests=1000,
        max_active_tasks=2,
        export_bucket=None,
    ),
    paths=dict(
        catalog="../../outputs/history/2024-07-01_2024-07-31/catalog",
        output="../../outputs/landsat",
        cache="../../data/processed/landsat_cache",
    ),
)


def validate(config):
    c = config
    if c["mode"] not in {"pre", "early", "retrospective"}:
        raise ValueError("Invalid temporal mode")
    if c["strategy"] not in {"latest", "series", "median", "climatology"}:
        raise ValueError("Invalid selection strategy")
    if c["strategy"] == "climatology" and c["mode"] != "pre":
        raise ValueError("Climatology requires pre-event mode")
    if c["availability_policy"] not in {"verified", "acquisition_proxy"}:
        raise ValueError("Invalid availability policy")
    if c["center"] not in {"first_detection", "snapshot_centroid"}:
        raise ValueError("Predictive centers must come from FIRMS")
    if c["download_mode"] not in {"direct", "batch"}:
        raise ValueError("Download mode must be direct or batch")
    if not set(c["sensors"]) <= {8, 9} or not c["sensors"]:
        raise ValueError("Landsat 8/9 required")
    if not set(c["products"]) <= {"L2", "TOA"} or not c["products"]:
        raise ValueError("Only L2 and calibrated TOA supported")
    if c["patch_size"] not in {64, 128, 256} or c["resolution"] not in {30, 100}:
        raise ValueError("Use 64/128/256 pixels and 30/100 metres")
    if not 1 <= c["workers"] <= 4 or c["limit_events"] < 1 or c["max_scenes"] < 1:
        raise ValueError("Invalid workers or limits")
    if not 0 <= c["min_valid_fraction"] <= 1:
        raise ValueError("Invalid valid fraction")
    if not 0 <= c["ring_inner_m"] < c["ring_outer_m"] or c["min_reference_pixels"] < 1:
        raise ValueError("Invalid reference ring")
    if not c["pre_days"] or any(d <= 0 for d in c["pre_days"]):
        raise ValueError("Invalid pre-event windows")
    if any(len(w) != 2 or not 0 < w[0] <= w[1] for w in c["post_windows"]):
        raise ValueError("Invalid post-event windows")
    return c


def load_config(path, overrides=None):
    path = Path(path).resolve()
    given = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    cfg = copy.deepcopy(DEFAULTS)
    for key, value in given.items():
        if key not in cfg:
            raise ValueError(f"Unknown Landsat option: {key}")
        if isinstance(value, dict):
            cfg[key].update(value)
        else:
            cfg[key] = value
    cfg.update({k: v for k, v in (overrides or {}).items() if v is not None})
    for name, value in cfg["paths"].items():
        cfg["paths"][name] = str((path.parent / value).resolve())
    cfg["provider"]["project"] = cfg["provider"]["project"] or os.getenv("GEE_PROJECT")
    return validate(cfg)
