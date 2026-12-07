import numpy as np
import pytest

from sardinia_fire.landsat.provider import SimulatedProvider
from sardinia_fire.landsat.spatial import (
    align,
    cached_fetch,
    make_grid,
    read_raster,
    validate_raster,
    write_raster,
)


def test_grid_alignment_geotiff_and_categorical_resampling(tmp_path):
    grid = make_grid(9, 40, 64)
    assert grid.left % 30 == 0 and grid.top % 30 == 0
    assert grid.key == make_grid(9, 40, 64).key
    values = np.arange(64 * 64, dtype=float).reshape(64, 64) % 2
    aligned = align(values, grid.transform, grid.crs, grid, categorical=True)
    np.testing.assert_array_equal(values, aligned)
    path = tmp_path / "test.tif"
    write_raster(
        path, {"valid": values}, grid, {"scene_id": "synthetic", "processing_version": "old"}
    )
    assert validate_raster(path, grid, ["valid"])
    np.testing.assert_array_equal(read_raster(path)["valid"], values)
    with pytest.raises(ValueError, match="grid"):
        validate_raster(path, make_grid(10, 40, 64))


def test_cached_download_integrity(tmp_path):
    grid = make_grid(9, 40, 64)
    provider = SimulatedProvider()
    scene = dict(scene_id="synthetic", collection="synthetic/L2", product="L2", simulated=True)
    _, directory = cached_fetch(provider, scene, grid, tmp_path)
    cached_fetch(provider, scene, grid, tmp_path)
    assert provider.fetch_count == 1
    (directory / "raw.npz").write_bytes(b"corrupted")
    with pytest.raises(ValueError, match="Corrupted"):
        cached_fetch(provider, scene, grid, tmp_path)


def test_bilinear_ignores_invalid_extremes():
    from affine import Affine

    grid = make_grid(9, 40, 64)
    values = np.ones((64, 64), dtype=float)
    values[20:30, 20:30] = 1e9
    valid = values == 1
    result = align(values, grid.transform * Affine.translation(0.5, 0.5),
                   grid.crs, grid, valid=valid)
    assert np.nanmax(result) == 1
    assert np.isnan(result).any()
