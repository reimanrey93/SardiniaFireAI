import numpy as np
import pytest
from test_landsat_optical import raw_l2

from sardinia_fire.landsat.config import DEFAULTS
from sardinia_fire.landsat.processing import kelvin_to_celsius, preprocess


def test_official_thermal_scales_and_l2sr():
    raw = raw_l2()
    output = preprocess(raw, dict(product="L2", processing_level="L2SP"), DEFAULTS["quality"])
    assert output["values"]["lst_k"][0, 0] == pytest.approx(45000 * 0.00341802 + 149)
    assert output["values"]["ST_QA"][0, 0] == 1
    assert output["values"]["ST_CDIST"][0, 0] == 5
    assert output["values"]["ST_EMIS"][0, 0] == pytest.approx(0.97)
    assert output["values"]["ST_EMSD"][0, 0] == 0.01
    assert kelvin_to_celsius([273.15])[0] == 0
    output = preprocess(raw, dict(product="L2", processing_level="L2SR"), DEFAULTS["quality"])
    assert np.isnan(output["values"]["lst_k"]).all()
    assert not output["thermal_valid"].any()
    assert output["optical_valid"].all()


def test_thermal_quality_and_missing_never_zero():
    raw = raw_l2()
    raw["ST_B10"][0, 0] = 0
    raw["ST_QA"][0, 1] = 1000
    raw["ST_CDIST"][0, 2] = 0
    output = preprocess(raw, dict(product="L2", processing_level="L2SP"), DEFAULTS["quality"])
    assert np.isnan(output["values"]["lst_k"][0, 0])
    assert not output["thermal_valid"][0, :3].any()
    assert output["thermal_valid"][1].all()


def test_toa_bt_already_kelvin_and_missing_band():
    raw = raw_l2()
    raw["B10"] = np.full((4, 4), 320.0)
    output = preprocess(raw, dict(product="TOA"), DEFAULTS["quality"])
    assert output["values"]["bt_b10_k"][0, 0] == 320
    assert np.isnan(output["values"]["bt_b11_k"]).all()
    assert not output["thermal_valid"].any()
