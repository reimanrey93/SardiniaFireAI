import copy

import numpy as np
import pytest
from test_landsat_optical import raw_l2

from sardinia_fire.landsat.config import DEFAULTS
from sardinia_fire.landsat.features import (
    anomalies,
    composite,
    spectral_indices,
    statistics,
    temporal_difference,
)
from sardinia_fire.landsat.processing import preprocess


def processed():
    result = preprocess(raw_l2(), dict(product="L2", processing_level="L2SP"), DEFAULTS["quality"])
    for name, value in dict(nir=0.6, red=0.2, blue=0.1, green=0.3, swir1=0.4, swir2=0.2).items():
        result["values"][name][:] = value
    return result


def test_indices_masking_and_zero_division():
    p = processed()
    indices = spectral_indices(p)
    assert indices["NDVI"][0, 0] == pytest.approx(0.5)
    assert indices["NDMI"][0, 0] == pytest.approx(0.2)
    assert indices["NBR"][0, 0] == pytest.approx(0.5)
    assert indices["NBR2"][0, 0] == pytest.approx(1 / 3)
    assert indices["EVI"][0, 0] == pytest.approx(1 / 2.05)
    assert indices["SAVI"][0, 0] == pytest.approx(0.6 / 1.3)
    assert indices["BSI"][0, 0] == pytest.approx(-0.1 / 1.3)
    assert indices["MNDWI"][0, 0] == pytest.approx(-1 / 7)
    p["valid"]["nir"][0, 0] = False
    assert np.isnan(spectral_indices(p)["NDVI"][0, 0])
    p["values"]["nir"][:] = -0.2
    assert np.isnan(spectral_indices(p)["NDVI"]).all()


def test_anomalies_support_mad_and_statistics():
    data = np.arange(16.0, dtype=float).reshape(4, 4) + 290
    reference = np.ones((4, 4), bool)
    result = anomalies(data, reference, reference, min_reference_pixels=5)
    assert result["reference_median"] == 297.5
    assert result["reference_mad"] == 4
    assert result["robust_z"][0, 0] == pytest.approx(-7.5 / (1.4826 * 4))
    assert not anomalies(data, reference, reference, 17)["reference_available"]
    assert statistics(data)["p99"] == pytest.approx(np.percentile(data, 99))
    assert statistics(data)["gradient_mean_k_per_m"] > 0
    assert statistics(np.full((4, 4), np.nan))["valid_fraction"] == 0


def test_temporal_differences_and_composite_causal_guards():
    before, after = processed(), processed()
    after["values"]["nir"][:] = 0.2
    metadata = [
        dict(
            grid_id="grid",
            sensor=8,
            product="L2",
            availability_verified=True,
            acquisition_time=f"2024-07-0{day}T00:00Z",
            available_at=f"2024-07-0{day}T01:00Z",
        )
        for day in [1, 2]
    ]
    difference = temporal_difference(before, after, metadata, "2024-07-03")
    assert difference["dNDVI"][0, 0] == pytest.approx(0.5)
    with pytest.raises(ValueError, match="Future"):
        temporal_difference(before, after, metadata, "2024-07-01T12:00Z")
    values, counts = composite([before, after], metadata, "2024-07-03")
    assert values["nir"][0, 0] == pytest.approx(0.4)
    assert counts["nir"][0, 0] == 2
    wrong = copy.deepcopy(metadata)
    wrong[1]["grid_id"] = "different"
    with pytest.raises(ValueError, match="grid"):
        composite([before, after], wrong, "2024-07-03")
