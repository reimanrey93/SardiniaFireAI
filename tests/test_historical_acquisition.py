import pandas as pd
import pytest

from sardinia_fire.ingestion.historical import acquire, download_plan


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
