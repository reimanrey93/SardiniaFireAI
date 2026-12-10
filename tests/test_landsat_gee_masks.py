"""Numerical EE expression double; these tests do not validate the remote service."""

import numpy as np
import pytest

from sardinia_fire.landsat.config import DEFAULTS
from sardinia_fire.landsat.gee import GEEProvider
from sardinia_fire.landsat.processing import preprocess
from sardinia_fire.landsat.provider import SimulatedProvider
from sardinia_fire.landsat.spatial import make_grid


class Image:
    def __init__(self, bands):
        self.bands = bands

    def select(self, names):
        names = [names] if isinstance(names, str) else names
        return Image({n: self.bands[n] for n in names})

    def op(self, other, fn):
        if isinstance(other, Image):
            other = next(iter(other.bands.values()))
        return Image({n: fn(v, other) for n, v in self.bands.items()})

    def gte(self, other):
        return self.op(other, np.greater_equal)

    def gt(self, other):
        return self.op(other, np.greater)

    def lte(self, other):
        return self.op(other, np.less_equal)

    def eq(self, other):
        return self.op(other, np.equal)

    def And(self, other):
        return self.op(other, np.logical_and)

    def bitwiseAnd(self, other):
        return self.op(other, np.bitwise_and)

    def rightShift(self, other):
        return self.op(other, np.right_shift)

    def multiply(self, other):
        return self.op(other, np.multiply)

    def mask(self):
        return Image({n: np.isfinite(v) for n, v in self.bands.items()})

    def updateMask(self, other):
        return self.op(other, lambda a, b: np.where(b, a, np.nan))

    def resample(self, method):
        assert method == "bilinear"
        # No spatial interpolation: inspect values presented to the interpolator.
        return self

    def addBands(self, other):
        return Image({**self.bands, **other.bands})

    def rename(self, names):
        return Image(dict(zip(names, self.bands.values(), strict=True)))

    def toFloat(self):
        return Image({n: v.astype(np.float32) for n, v in self.bands.items()})

    def toInt32(self):
        return Image({n: v.astype(np.int32) for n, v in self.bands.items()})

    def unmask(self, value, sameFootprint=False):
        return Image({n: np.where(np.isfinite(v), v, value) for n, v in self.bands.items()})


@pytest.mark.parametrize("product", ["L2", "TOA"])
@pytest.mark.parametrize("water", [False, True])
def test_native_masks_match_local_and_exclude_interpolation_contaminants(product, water):
    scene = dict(scene_id="fixture", product=product, processing_level="L2SP")
    raw = SimulatedProvider()._arrays(scene, make_grid(9, 40, 64))
    raw["QA_PIXEL"][0, :6] = [1, 2, 4, 8, 16, 32]
    raw["QA_PIXEL"][1, 0] = 128
    raw["QA_RADSAT"][2, 0] = 1 << 5
    raw["QA_RADSAT"][3, 0] = 1 << 11
    swir = "SR_B6" if product == "L2" else "B6"
    raw[swir][2, 0] = 60000
    quality = {**DEFAULTS["quality"], "mask_water": water}
    provider = GEEProvider("offline", quality=quality)
    provider._image = lambda _: Image(raw)
    masks = provider._valid_masks(Image(raw), scene, quality)
    local = preprocess(raw, scene, quality)
    for band, name in zip(
        [f"SR_B{i}" if product == "L2" else f"B{i}" for i in range(2, 8)],
        ["blue", "green", "red", "nir", "swir1", "swir2"],
        strict=True,
    ):
        np.testing.assert_array_equal(next(iter(masks[band].bands.values())), local["valid"][name])
    thermal = (
        [("ST_B10", "lst_k")] if product == "L2" else [("B10", "bt_b10_k"), ("B11", "bt_b11_k")]
    )
    for band, name in thermal:
        np.testing.assert_array_equal(next(iter(masks[band].bands.values())), local["valid"][name])
    output = provider._resampled(scene).bands
    assert output[swir][2, 0] == -9999
    assert output["evidence_" + swir][2, 0] == 60000
    np.testing.assert_array_equal(output["QA_PIXEL"], raw["QA_PIXEL"])
    # Inventory reapplies QA to the float export image. The remote service rejects
    # bitwise operations on floats; the double must not silently cast operands.
    target_masks = provider._valid_masks(Image(output), scene, quality)
    assert not next(iter(target_masks[swir].bands.values()))[2, 0]
    converted = {n: np.where(a == -9999, np.nan, a) for n, a in output.items()}
    processed = preprocess(converted, scene, quality)
    assert np.isnan(processed["values"]["swir1"][2, 0])
    assert np.isfinite(processed["evidence"]["swir1"][2, 0])
