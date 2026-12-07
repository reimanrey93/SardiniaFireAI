"""Deterministic metric grids and georeferenced integrity-checked patch storage."""

import json
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path

import numpy as np
import rasterio
from affine import Affine
from pyproj import CRS, Transformer
from rasterio.warp import Resampling, reproject
from shapely.geometry import Polygon, mapping

from sardinia_fire.catalog import run_stage
from sardinia_fire.landsat import PROCESSING_VERSION


@dataclass(frozen=True)
class Grid:
    crs: str
    resolution: float
    width: int
    height: int
    left: float
    top: float

    @property
    def transform(self):
        return Affine(self.resolution, 0, self.left, 0, -self.resolution, self.top)

    def geojson(self):
        transform = Transformer.from_crs(self.crs, 4326, always_xy=True)
        corners = [
            (self.left, self.top),
            (self.left + self.width * self.resolution, self.top),
            (self.left + self.width * self.resolution, self.top - self.height * self.resolution),
            (self.left, self.top - self.height * self.resolution),
        ]
        return mapping(Polygon([transform.transform(x, y) for x, y in corners]))

    @property
    def key(self):
        return sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()[:24]


def make_grid(longitude, latitude, size=128, resolution=30, crs="EPSG:32632"):
    parsed = CRS(crs)
    if not parsed.is_projected or any(axis.unit_name != "metre" for axis in parsed.axis_info):
        raise ValueError("Projected metre CRS required")
    if size not in {64, 128, 256} or resolution not in {30, 100}:
        raise ValueError("Unsupported patch size/resolution")
    if not np.isfinite([longitude, latitude]).all() or not -90 <= latitude <= 90:
        raise ValueError("Invalid center")
    x, y = Transformer.from_crs(4326, parsed, always_xy=True).transform(longitude, latitude)
    x, y = np.floor(x / resolution + 0.5) * resolution, np.floor(y / resolution + 0.5) * resolution
    return Grid(
        parsed.to_string(),
        resolution,
        size,
        size,
        float(x - size * resolution / 2),
        float(y + size * resolution / 2),
    )


def align(array, source_transform, source_crs, grid, categorical=False, valid=None):
    """Explicit nodata-aware bilinear/nearest resampling to the common grid."""
    array = np.asarray(array, dtype=np.float32)
    if valid is not None:
        array = np.where(valid, array, np.nan)
    target = np.full((grid.height, grid.width), np.nan, dtype=np.float32)
    reproject(
        np.asarray(array, dtype=np.float32),
        target,
        src_transform=source_transform,
        src_crs=source_crs,
        src_nodata=np.nan,
        dst_transform=grid.transform,
        dst_crs=grid.crs,
        dst_nodata=np.nan,
        resampling=Resampling.nearest if categorical else Resampling.bilinear,
    )
    return target


def write_raster(path, bands, grid, metadata, units=None):
    path = Path(path)
    names = list(bands)

    if not names or any(np.asarray(bands[n]).shape != (grid.height, grid.width) for n in names):
        raise ValueError("Raster band shape mismatch")

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tif.tmp")

    with rasterio.open(
        temporary,
        "w",
        driver="GTiff",
        width=grid.width,
        height=grid.height,
        count=len(names),
        dtype="float32",
        crs=grid.crs,
        transform=grid.transform,
        nodata=np.nan,
        compress="deflate",
    ) as dataset:
        for index, name in enumerate(names, start=1):
            dataset.write(
                np.asarray(bands[name], dtype=np.float32),
                index,
            )
            dataset.set_band_description(index, name)
            dataset.update_tags(
                index,
                units=(units or {}).get(name, "indicator"),
            )

        tags = {k: json.dumps(v, default=str) for k, v in metadata.items()}

        tags.update(
            processing_version=PROCESSING_VERSION,
            resolution_m=str(grid.resolution),
            grid_id=grid.key,
        )

        dataset.update_tags(**tags)

    temporary.replace(path)


def validate_raster(path, grid=None, names=None):
    with rasterio.open(path) as dataset:
        if dataset.crs is None or not dataset.count or dataset.nodata is None:
            raise ValueError("Invalid raster georeferencing or nodata")
        if grid and (
            dataset.crs != CRS(grid.crs)
            or dataset.transform != grid.transform
            or (dataset.width, dataset.height) != (grid.width, grid.height)
        ):
            raise ValueError("Raster grid mismatch")
        if names and list(dataset.descriptions) != list(names):
            raise ValueError("Raster band schema mismatch")
        dataset.read()  # Force decode: headers alone do not establish file integrity.
    return True


def read_raster(path):
    with rasterio.open(path) as ds:
        return dict(zip(ds.descriptions, ds.read(), strict=True))


def cached_fetch(provider, scene, grid, root, download_mode="direct"):
    request = dict(
        scene_id=scene["scene_id"],
        collection=scene["collection"],
        grid=asdict(grid),
        generated=scene.get("product_generated"),
        simulated=scene.get("simulated", False),
        quality=getattr(provider, "quality_options", None),
        resampling="masked_continuous_bilinear_qa_nearest",
        version=PROCESSING_VERSION,
    )
    signature = sha256(json.dumps(request, sort_keys=True, default=str).encode()).hexdigest()

    def produce(path):
        arrays = (
            provider.fetch_batch(scene, grid)
            if download_mode == "batch"
            else provider.fetch(scene, grid)
        )
        if not arrays or any(
            np.asarray(v).shape != (grid.height, grid.width) for v in arrays.values()
        ):
            raise ValueError("Provider returned incompatible grid")
        if not {"QA_PIXEL", "QA_RADSAT"} <= set(arrays):
            raise ValueError("Provider omitted required QA")
        np.savez_compressed(path / "raw.npz", **arrays)
        (path / "request.json").write_text(json.dumps(request, indent=2), encoding="utf-8")

    directory = run_stage(root, signature, signature, produce, resume=True)
    with np.load(directory / "raw.npz", allow_pickle=False) as arrays:
        return {name: arrays[name] for name in arrays.files}, directory
