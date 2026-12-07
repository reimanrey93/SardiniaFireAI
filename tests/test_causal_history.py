import pandas as pd
import pytest
from pandas.testing import assert_frame_equal
from test_historical_clustering import points

from sardinia_fire.clustering.causal import replay
from sardinia_fire.features.historical import snapshot_features


def test_future_observations_do_not_change_past_snapshots():
    data = points((0, 1, 2, 20), (0, 20, 40, 10))
    cut = data.acq_datetime_utc.iloc[0] + pd.Timedelta(hours=12)
    before = replay(data.iloc[:3], cut)
    after = replay(data, cut + pd.Timedelta(hours=48))
    historical = after[0].loc[after[0].cutoff_utc.le(cut)].reset_index(drop=True)
    assert_frame_equal(before[0], historical)
    ids = set(before[0].snapshot_id)
    assert_frame_equal(before[1], after[1].loc[
        after[1].snapshot_id.isin(ids)].reset_index(drop=True))
    assert before[0].horizon_h.tolist() == [0, 0, 6, 12]
    assert before[0].availability_proxy.all()
    original_features = snapshot_features(before[0], before[1], data.iloc[:3])
    extended_features = snapshot_features(after[0], after[1], data)
    assert_frame_equal(original_features, extended_features.loc[
        extended_features.snapshot_id.isin(ids)].reset_index(drop=True))


def test_late_availability_and_retrospective_ids_ignored():
    data = points((0, 1), (0, 20))
    data["available_at"] = data.acq_datetime_utc
    data.loc[1, "available_at"] += pd.Timedelta(hours=20)
    data["event_id"] = ["future-final-fire"] * 2
    cut = data.acq_datetime_utc.iloc[0] + pd.Timedelta(hours=12)
    snapshots, members, _ = replay(data, cut, min_samples=1)
    assert set(members.detection_id) == {"d0"}
    assert not snapshots.availability_proxy.any()
    assert snapshots.horizon_h.tolist() == [0, 6, 12]
    data.loc[1, "available_at"] = data.acq_datetime_utc.iloc[0]
    with pytest.raises(ValueError, match="precedes"):
        replay(data, cut)


def test_merge_logged_and_first_detection_provisional():
    data = points((0, 0, 2), (0, 2000, 1000))
    snapshots, _, transitions = replay(data, "2025-01-03T00:00Z", eps_space_m=1100,
                                       min_samples=1)
    assert transitions.transition.eq("merged").sum() == 1
    assert transitions.transition.eq("retired").sum() == 1
    assert snapshots.loc[snapshots.horizon_h.eq(0)].shape[0] == 2
    assert snapshots.loc[snapshots.horizon_h.eq(6)].shape[0] == 1
