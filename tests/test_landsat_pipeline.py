import copy
import json

import geopandas as gpd
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal
from shapely.geometry import Point

from sardinia_fire.catalog import file_hash
from sardinia_fire.clustering.causal import replay
from sardinia_fire.landsat.cli import COMMANDS, execute, run_root
from sardinia_fire.landsat.config import COLLECTIONS, DEFAULTS
from sardinia_fire.landsat.pipeline import targets
from sardinia_fire.landsat.provider import SimulatedProvider, TransientProviderError
from sardinia_fire.landsat.reporting import validate_outputs
from sardinia_fire.landsat.spatial import read_raster


def fixture(tmp_path):
    catalog = tmp_path / "catalog"
    catalog.mkdir()
    points = gpd.GeoDataFrame(
        dict(
            detection_id=["d0", "d1"],
            acq_datetime_utc=pd.to_datetime(["2024-07-01T00:00Z", "2024-07-01T01:00Z"]),
            satellite=["Terra"] * 2,
        ),
        geometry=[Point(9, 40), Point(9.001, 40)],
        crs=4326,
    )
    snapshots, members, _ = replay(points, "2024-07-01T06:00Z", min_samples=1, horizons=[0, 6])
    points.to_parquet(catalog / "detections.parquet", index=False)
    snapshots.to_parquet(catalog / "snapshots.parquet", index=False)
    members.to_parquet(catalog / "snapshot_detections.parquet", index=False)
    config = copy.deepcopy(DEFAULTS)
    config.update(patch_size=64, horizon=6, strategy="series", sensors=[8], limit_events=1)
    config["paths"] = dict(
        catalog=str(catalog), output=str(tmp_path / "output"), cache=str(tmp_path / "cache")
    )
    scenes = [
        dict(
            scene_id=f"synthetic_{product}_{hour}",
            collection=COLLECTIONS[f"L8_{product}"],
            sensor=8,
            product=product,
            acquisition_time=f"2024-07-01T0{hour}:00:00Z",
            available_at=f"2024-07-01T0{hour + 1}:00:00Z",
            availability_verified=True,
            processing_level="L2SP" if product == "L2" else "TOA",
            wrs_path=192,
            wrs_row=32,
            cloud_cover=2,
            simulated=True,
        )
        for product in ("L2", "TOA")
        for hour in (2, 4)
    ]
    return config, scenes


@pytest.mark.parametrize("empty", [False, True])
def test_simulated_full_pipeline_and_resume(tmp_path, empty):
    config, scenes = fixture(tmp_path)
    provider = SimulatedProvider([] if empty else scenes)
    for command in COMMANDS:
        execute(command, config, provider)
    root = run_root(config)
    features = pd.read_parquet(root / "features" / "features.parquet")
    assert len(features) == (0 if empty else 4)
    for command in COMMANDS:
        execute(command, config, provider, resume=True)
    assert provider.fetch_count == (0 if empty else 4)
    if not empty:
        assert features.simulated.all()
        assert "lst_k_mean" in features and "bt_b10_k_mean" in features
        assert pd.read_parquet(root / "features" / "temporal.parquet").shape[0] == 2
        assert len(list((root / "visualize").glob("*.png"))) == 4
    else:
        summary = json.loads((root / "audit" / "summary.json").read_text())
        assert summary["fraction_events_without_usable_landsat"] == 1


@pytest.mark.parametrize("mode", ["pre", "early"])
@pytest.mark.parametrize("policy", ["verified", "acquisition_proxy"])
def test_future_scenes_do_not_change_predictive_products(tmp_path, mode, policy):
    config, scenes = fixture(tmp_path)
    config.update(mode=mode, availability_policy=policy, pre_days=[7])
    if mode == "pre":
        for scene in scenes:
            for field in ("acquisition_time", "available_at"):
                scene[field] = (pd.Timestamp(scene[field]) - pd.Timedelta(days=1)).isoformat()
    if policy == "acquisition_proxy":
        for scene in scenes:
            scene.update(available_at=None, availability_verified=False)
    for command in COMMANDS[:6]:
        execute(command, config, SimulatedProvider(scenes))
    first_root = run_root(config)
    extra = dict(
        scenes[0],
        scene_id="future",
        acquisition_time="2024-07-02T00:00:00Z",
        available_at="2024-07-03T00:00:00Z",
    )
    other = copy.deepcopy(config)
    other["paths"]["output"] = str(tmp_path / "second")
    for command in COMMANDS[:6]:
        execute(command, other, SimulatedProvider([*scenes, extra]))
    second_root = run_root(other)
    assert_frame_equal(
        pd.read_parquet(first_root / "features" / "features.parquet"),
        pd.read_parquet(second_root / "features" / "features.parquet"),
    )
    for path in (first_root / "preprocess").rglob("*.tif"):
        assert file_hash(path) == file_hash(second_root / path.relative_to(first_root))
        assert read_raster(path)


def test_firms_centers_ignore_unrelated_labels_and_dry_run(tmp_path):
    config, _ = fixture(tmp_path)
    before = targets(config)
    pd.DataFrame(dict(official_area_ha=[1e9], longitude=[0], latitude=[0])).to_parquet(
        tmp_path / "catalog" / "cfva.parquet"
    )
    assert_frame_equal(before, targets(config))
    execute("all", config, dry_run=True)
    assert not run_root(config).exists()


def test_interrupted_download_reuses_completed_cache(tmp_path):
    config, scenes = fixture(tmp_path)

    class Interrupted(SimulatedProvider):
        broken = True

        def fetch(self, scene, grid):
            if scene["scene_id"] == scenes[1]["scene_id"] and self.broken:
                raise TransientProviderError("synthetic interruption")
            return super().fetch(scene, grid)

    provider = Interrupted(scenes)
    execute("inventory", config, provider)
    execute("select", config, provider)
    with pytest.raises(TransientProviderError):
        execute("download", config, provider)
    assert provider.fetch_count >= 1
    provider.broken = False
    execute("download", config, provider, resume=True)
    assert provider.fetch_count == 4


def test_cli_explicit_proxy(capsys):
    from sardinia_fire.landsat.cli import main

    main(["all", "--availability-policy", "acquisition_proxy", "--dry-run"])
    assert json.loads(capsys.readouterr().out)["availability_policy"] == "acquisition_proxy"


def test_landsat_validation_rejects_partial_run(tmp_path):
    config, scenes = fixture(tmp_path)
    execute("inventory", config, SimulatedProvider(scenes))
    with pytest.raises(FileNotFoundError):
        validate_outputs(run_root(config))


def test_landsat_validation_propagates_unreadable_stage(tmp_path, monkeypatch):
    from pathlib import Path

    original = Path.read_text

    def inaccessible(path, *args, **kwargs):
        if path == tmp_path / "inventory" / "manifest.json":
            raise PermissionError("unreadable inventory")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", inaccessible)
    with pytest.raises(PermissionError, match="unreadable inventory"):
        validate_outputs(tmp_path)


def test_independent_modalities_update_saved_coverage(tmp_path):
    import numpy as np

    from sardinia_fire.landsat.spatial import make_grid

    config, scenes = fixture(tmp_path)
    config.update(strategy="latest", products=["L2"])
    scenes = [s for s in scenes if s["product"] == "L2"]
    provider = SimulatedProvider(scenes)
    raw = provider._arrays(scenes[-1], make_grid(9, 40, 64))
    raw["ST_B10"][:] = np.nan
    provider.arrays[scenes[-1]["scene_id"]] = raw
    for command in COMMANDS[:5]:
        execute(command, config, provider)
    root = run_root(config) / "preprocess"
    metas = [json.loads(p.read_text()) for p in root.glob("*/metadata.json")]
    assert len(metas) == 2
    older = next(m for m in metas if m["scene_id"] == scenes[0]["scene_id"])
    assert older["optical_valid_fraction"] == 0
    assert older["thermal_valid_fraction"] == 1
    assert np.isnan(read_raster(root / older["asset_id"] / "optical.tif")["red"]).all()
