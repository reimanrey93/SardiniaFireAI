import copy

import numpy as np
import pytest

from sardinia_fire.landsat.config import DEFAULTS, L2_BANDS
from sardinia_fire.landsat.processing import preprocess_optical, qa_masks


def raw_l2(shape=(4, 4)):
    raw = {b: np.full(shape, 10000.0, dtype=float) for b in L2_BANDS}
    raw.update(
        QA_PIXEL=np.zeros(shape),
        QA_RADSAT=np.zeros(shape),
        SR_QA_AEROSOL=np.full(shape, 2.0),
        ST_B10=np.full(shape, 45000.0),
        ST_QA=np.full(shape, 100.0),
        ST_CDIST=np.full(shape, 500.0),
        ST_EMIS=np.full(shape, 9700.0),
        ST_EMSD=np.full(shape, 100.0),
    )
    return raw


@pytest.mark.parametrize("bit", range(6))
def test_qa_pixel_bits(bit):
    raw = raw_l2()
    raw["QA_PIXEL"][0, 0] = 1 << bit
    masks = qa_masks(raw, DEFAULTS["quality"])
    assert not masks["clear"][0, 0]
    assert masks["clear"][1, 1]


def test_scale_saturation_and_extremes_are_preserved():
    raw = raw_l2()
    raw["SR_B7"][0, 0] = 65000
    raw["QA_RADSAT"][0, 0] = 1 << 6
    output = preprocess_optical(raw, dict(product="L2"), DEFAULTS["quality"])
    assert output["values"]["blue"][1, 1] == pytest.approx(0.075)
    assert output["values"]["swir2"][0, 0] > 1
    assert not output["valid"]["swir2"][0, 0]
    assert output["valid"]["blue"][0, 0]
    assert output["masks"]["saturated_b7"][0, 0]
    assert not output["masks"]["thermal_saturation_known"].any()


def test_water_policy_and_toa_not_scaled_twice():
    raw = raw_l2()
    raw["QA_PIXEL"][0, 0] = 128
    quality = copy.deepcopy(DEFAULTS["quality"])
    assert qa_masks(raw, quality)["clear"][0, 0]
    quality["mask_water"] = True
    assert not qa_masks(raw, quality)["clear"][0, 0]
    raw.update({f"B{i}": np.full((4, 4), 0.2) for i in range(2, 8)})
    output = preprocess_optical(raw, dict(product="TOA"), quality)
    assert output["values"]["blue"][1, 1] == 0.2
