import json

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box

from sardinia_fire.catalog import read_table, validate_catalog
from sardinia_fire.historical_cli import COMMANDS, execute


def setup_config(tmp_path, empty=False):
    raw, cfva = tmp_path / "raw", tmp_path / "cfva"
    raw.mkdir()
    cfva.mkdir()
    frame = pd.DataFrame(dict(latitude=[40.] * 3, longitude=[9., 9.001, 9.002],
                              acq_date=["2024-07-01"] * 3, acq_time=[0, 100, 200],
                              satellite=["Terra"] * 3, confidence=[80] * 3, frp=[10.] * 3))
    if empty:
        frame = frame.iloc[:0]
    frame.to_csv(raw / "MODIS_SP_2024-07-01.csv", index=False)
    boundary = tmp_path / "boundary.parquet"
    gpd.GeoDataFrame(geometry=[box(8, 39, 10, 41)], crs=4326).to_parquet(boundary)
    ref = gpd.GeoDataFrame(dict(year=[2024], source_fire_id=["cfva1"],
                                fire_date=["2024-07-01"], totale_ha=[1.]),
                           geometry=[box(9, 40, 9.01, 40.01)], crs=4326)
    ref.to_parquet(cfva / "2024.parquet")
    return dict(start="2024-07-01", end="2024-07-03", sources=["MODIS_SP"],
                paths=dict(firms_raw=str(raw), cfva_raw=str(cfva), boundary=str(boundary),
                           run=str(tmp_path / "run")),
                clustering=dict(implementation="sparse", eps_space_m=1500,
                                eps_time_h=24, min_samples=3),
                replay=dict(horizons=[0, 6, 12, 24, 48]), matching={})


@pytest.mark.parametrize("empty", [False, True])
def test_end_to_end_local_synthetic_and_resume(tmp_path, empty):
    cfg = setup_config(tmp_path, empty)
    for command in COMMANDS[1:]:
        execute(command, cfg)
    root = tmp_path / "run"
    tables = {p.stem: read_table(p) for p in (root / "catalog").glob("*.parquet")}
    assert validate_catalog(tables)
    assert len(tables["detections"]) == (0 if empty else 3)
    assert (root / "audit" / "historical_distributions.png").exists()
    for command in COMMANDS[1:]:
        execute(command, cfg, resume=True)
    tables["event_detections"].loc[0, "detection_id"] = "broken"
    with pytest.raises(ValueError):
        validate_catalog(tables)
    manifest = json.loads((root / "catalog" / "manifest.json").read_text())
    assert "snapshots.parquet" in manifest["files"]


def test_dry_run_has_no_writes(tmp_path):
    cfg = setup_config(tmp_path)
    execute("all", cfg, dry_run=True)
    assert not (tmp_path / "run").exists()


def test_mixed_product_metadata_survives_parquet(tmp_path):
    """Real FIRMS mixes MODIS numeric confidence with VIIRS letter categories."""
    cfg = setup_config(tmp_path)
    raw = tmp_path / "raw"
    modis_path = raw / "MODIS_SP_2024-07-01.csv"
    modis = pd.read_csv(modis_path).assign(version=6.1)
    modis.to_csv(modis_path, index=False)
    viirs = modis.assign(satellite="N", confidence="n", version="2.0NRT")
    viirs.to_csv(raw / "VIIRS_SNPP_SP_20240701_5d.csv", index=False)
    cfg["sources"].append("VIIRS_SNPP_SP")
    execute("consolidate-firms", cfg)
    result = read_table(tmp_path / "run/consolidate-firms/detections.parquet")
    assert len(result) == 6
    assert set(result.confidence) == {"80", "n"}
    assert set(result.version) == {"6.1", "2.0NRT"}
    assert result.confidence.equals(result.confidence_raw)
    assert result.detection_id.is_unique
    assert result.source_sha256.str.fullmatch("[a-f0-9]{64}").all()
    execute("consolidate-firms", cfg, resume=True)
