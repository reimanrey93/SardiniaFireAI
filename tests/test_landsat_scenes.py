import copy

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from sardinia_fire.landsat.config import DEFAULTS
from sardinia_fire.landsat.scenes import select_scenes


def candidates():
    return pd.DataFrame(
        [
            dict(
                scene_id=f"s{i}",
                snapshot_id="snapshot",
                event_id="op",
                sensor=8,
                product="L2",
                acquisition_time=f"2024-07-01T{h:02}:00:00Z",
                available_at=f"2024-07-01T{h + 1:02}:00:00Z",
                availability_verified=True,
                cutoff_time="2024-07-01T12:00:00Z",
                first_detection="2024-07-01T00:00:00Z",
                window="during",
                window_start="2024-07-01T00:00:00Z",
                window_end="2024-07-01T12:00:00.001Z",
                optical_valid_fraction=0.9,
                thermal_valid_fraction=0.8,
                processing_level="L2SP",
            )
            for i, h in enumerate([2, 10, 16])
        ]
    )


def test_future_and_late_scenes_excluded_deterministically():
    config = copy.deepcopy(DEFAULTS)
    before = select_scenes(candidates().iloc[:2], config)
    after = select_scenes(candidates().sample(frac=1, random_state=42), config)
    assert_frame_equal(before, after.loc[after.scene_id.ne("s2")].reset_index(drop=True))
    assert after.loc[after.selected, "scene_id"].tolist() == ["s1"]
    frame = candidates()
    frame.loc[1, "available_at"] = "2024-07-02T00:00:00Z"
    assert select_scenes(frame, config).loc[lambda x: x.selected, "scene_id"].tolist() == ["s0"]


def test_unknown_availability_and_l2sr():
    frame = candidates().iloc[:1].copy()
    frame["available_at"] = None
    frame["availability_verified"] = False
    frame["processing_level"] = "L2SR"
    config = copy.deepcopy(DEFAULTS)
    assert not select_scenes(frame, config).selected.any()
    config["availability_policy"] = "acquisition_proxy"
    result = select_scenes(frame, config)
    assert result.selected_optical.all()
    assert not result.selected_thermal.any()
    assert result.availability_proxy.all()


def test_bad_publication_time_rejected():
    frame = candidates()
    frame.loc[0, "available_at"] = "2023-01-01T00:00:00Z"
    with pytest.raises(ValueError, match="precedes"):
        select_scenes(frame, DEFAULTS)


@pytest.mark.parametrize(
    "column,value",
    [
        ("acquisition_time", None),
        ("cutoff_time", None),
        ("available_at", None),
        ("optical_valid_fraction", 1.1),
    ],
)
def test_invalid_scene_metadata(column, value):
    frame = candidates()
    frame.loc[0, column] = value
    with pytest.raises(ValueError):
        select_scenes(frame, DEFAULTS)


def test_zero_coverage_never_selected():
    frame = candidates()
    frame[["optical_valid_fraction", "thermal_valid_fraction"]] = 0.0
    assert not select_scenes(frame, {**DEFAULTS, "min_valid_fraction": 0}).selected.any()
