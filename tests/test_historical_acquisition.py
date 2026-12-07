import pandas as pd
import pytest

from sardinia_fire.ingestion.historical import acquire, download_plan


def test_shared_quota_stops_before_download(monkeypatch):
    from types import SimpleNamespace

    from sardinia_fire.ingestion import historical

    monkeypatch.setattr(historical, "get_map_key", lambda: "synthetic-placeholder")
    response = SimpleNamespace(raise_for_status=lambda: None,
                               json=lambda: {"transaction_limit": 5000,
                                             "current_transactions": 4990})
    monkeypatch.setattr(historical.requests, "get", lambda *a, **k: response)
    with pytest.raises(RuntimeError, match="quota reserve"):
        historical.check_quota()


def test_multiyear_consolidation_deduplication_and_utc(tmp_path):
    import geopandas as gpd
    from shapely.geometry import box

    from sardinia_fire.ingestion.historical import consolidate

    paths = []
    for suffix, date in [("first", "2023-12-31"), ("copy", "2023-12-31"),
                         ("next", "2024-01-01")]:
        path = tmp_path / f"MODIS_SP_{suffix}.csv"
        pd.DataFrame([dict(latitude=40., longitude=9., acq_date=date, acq_time=5,
                           satellite="Terra", confidence=80, frp=10)]).to_csv(path, index=False)
        paths.append(path)
    boundary = gpd.GeoDataFrame(geometry=[box(8, 39, 10, 41)], crs=4326)
    result = consolidate(paths, boundary, "2023-12-31", "2024-01-01")
    assert len(result) == 2
    assert result.duplicate_count.tolist() == [1, 0]
    assert result.acq_datetime_utc.dt.year.tolist() == [2023, 2024]
    assert result.acq_datetime_utc.dt.minute.tolist() == [5, 5]
    assert str(result.acq_datetime_utc.dt.tz) == "UTC"


def test_availability_is_not_zero_fires():
    available = pd.DataFrame([dict(data_id="VIIRS_NOAA21_SP", min_date="2024-01-01",
                                   max_date="2025-12-31")])
    plan = download_plan("2023-12-31", "2024-01-02", ["VIIRS_NOAA21_SP"], available)
    assert plan.status.tolist() == ["unavailable", "planned", "planned"]
    with pytest.raises(ValueError, match="unknown"):
        download_plan("2024-01-01", "2024-01-02", ["MODIS_SP"], available)


def test_cache_resume_retry_and_dry_run(tmp_path):
    available = pd.DataFrame([dict(data_id="MODIS_SP", min_date="2000-01-01",
                                   max_date="2025-12-31")])
    calls = []

    def fetch(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise ConnectionError("synthetic")
        return pd.DataFrame([dict(latitude=40, longitude=9, acq_date="2024-01-01",
                                  acq_time=30, satellite="Terra", confidence=80, frp=5)])

    args = dict(start="2024-01-01", end="2024-01-01", root=tmp_path / "raw",
                sources=["MODIS_SP"], availability=available,
                downloader=fetch, sleeper=lambda _: None)
    acquire(**args, dry_run=True)
    assert not args["root"].exists()
    assert acquire(**args).status.tolist() == ["downloaded"]
    assert acquire(**args, resume=True).status.tolist() == ["cached"]
    assert len(calls) == 2
    with pytest.raises(FileExistsError):
        acquire(**args)
