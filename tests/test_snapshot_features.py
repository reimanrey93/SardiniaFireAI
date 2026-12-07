import json

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal
from test_historical_clustering import points

from sardinia_fire.clustering.causal import replay
from sardinia_fire.features.historical import snapshot_features


def test_thermal_temporal_and_no_labels_or_future_predictors():
    data = points()
    data["frp_mw"] = [10., 20., 30.]
    data["brightness"] = [300., 310., 320.]
    snapshots, members, _ = replay(data, "2025-01-01T12:00Z", min_samples=1)
    result = snapshot_features(snapshots, members, data)
    last = result.iloc[-1]
    assert last.frp_sum_mw == 60
    assert last.frp_slope_mw_h == pytest.approx(10)
    assert last.duration_h == 2
    assert last.mean_acquisition_gap_h == 1
    thermal = json.loads(last.brightness_by_product_band_json)
    assert thermal["MODIS_SP"]["brightness"]["mean_k"] == 310
    data["official_area_ha"] = 999999
    data["event_id"] = "retrospective"
    assert_frame_equal(result, snapshot_features(snapshots, members, data))
    data["available_at"] = pd.Timestamp("2026-01-01", tz="UTC")
    with pytest.raises(ValueError, match="Future"):
        snapshot_features(snapshots, members, data)
