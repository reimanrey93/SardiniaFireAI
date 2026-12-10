"""Lazy Earth Engine adapter. No interactive authentication is started here."""

import io
import threading

import numpy as np
import pandas as pd
import requests

from sardinia_fire.landsat.config import DEFAULTS, L2_BANDS, TOA_BANDS
from sardinia_fire.landsat.provider import (
    PermanentProviderError,
    RequestBudget,
    TransientProviderError,
)


def remote_call(function):
    """Classify without exposing signed URLs or credentials in exception text."""
    try:
        return function()
    except (requests.Timeout, requests.ConnectionError):
        raise TransientProviderError("Temporary remote connection failure") from None
    except Exception as error:
        code = getattr(getattr(error, "resp", None), "status", None)
        code = code or getattr(getattr(error, "response", None), "status_code", None)
        message = str(error).lower()
        temporary = code in {408, 429, 500, 502, 503, 504} or any(
            word in message for word in ("too many requests", "temporarily", "timed out", "429")
        )
        error_type = TransientProviderError if temporary else PermanentProviderError
        raise error_type("Earth Engine request failed; check access, query or quota") from None


class GEEProvider:
    def __init__(
        self,
        project,
        retries=3,
        min_interval_s=1.0,
        max_requests=1000,
        max_active_tasks=2,
        export_bucket=None,
        quality=None,
        **ignored,
    ):
        if not project:
            raise ValueError("Configure GEE_PROJECT or provider.project before remote execution")
        self.quality_options = dict(DEFAULTS["quality"] if quality is None else quality)
        self.project = project
        self.budget = RequestBudget(retries, min_interval_s, max_requests)
        self.ee = None
        self.max_active_tasks = max_active_tasks
        self.export_bucket = export_bucket
        self.remote_lock = threading.Lock()

    def initialize(self):
        if self.ee is None:
            import ee

            # Uses previously configured user credentials or application default credentials.
            self.budget.call(lambda: remote_call(lambda: ee.Initialize(project=self.project)))
            self.ee = ee

    def _call(self, fn):
        self.initialize()
        # The EE Python HTTP client is shared: serialize remote calls, local workers
        # may still validate/store concurrently. No increase of project concurrency.
        with self.remote_lock:
            return self.budget.call(lambda: remote_call(fn))

    def search(self, collection, region, start, end, max_scenes):
        self.initialize()
        images = (
            self.ee.ImageCollection(collection)
            .filterBounds(self.ee.Geometry(region))
            .filterDate(start, end)
            .sort("system:index")
        )
        payload = self._call(lambda: images.limit(max_scenes + 1).getInfo())
        if len(payload["features"]) > max_scenes:
            raise PermanentProviderError("Scene limit exceeded; narrow search window")
        rows = []
        for feature in payload["features"]:
            p = feature["properties"]
            product = "L2" if collection.endswith("_L2") else "TOA"
            rows.append(
                dict(
                    scene_id=feature["id"],
                    collection=collection,
                    product=product,
                    sensor=8 if "/LC08/" in collection else 9,
                    acquisition_time=pd.to_datetime(
                        p["system:time_start"], unit="ms", utc=True
                    ).isoformat(),
                    available_at=None,
                    availability_verified=False,
                    availability_source="unknown_not_product_generation",
                    product_generated=p.get("DATE_PRODUCT_GENERATED"),
                    wrs_path=p.get("WRS_PATH"),
                    wrs_row=p.get("WRS_ROW"),
                    processing_level=p.get("PROCESSING_LEVEL", "TOA"),
                    cloud_cover=p.get("CLOUD_COVER"),
                    simulated=False,
                )
            )
        return rows

    def _image(self, scene):
        return self.ee.Image(scene["scene_id"])

    def _valid_masks(self, image, scene, quality):
        """Per-band native QA, with the same thresholds as local preprocessing."""
        # Direct-export images are float32, including nearest-neighbour QA.
        # EE bit operations require integer operands even for integral values.
        qa = image.select("QA_PIXEL").toInt32()
        sat = image.select("QA_RADSAT").toInt32()
        clear = qa.gte(0).And(sat.gte(0))
        clear = clear.And(qa.bitwiseAnd(63 | (128 if quality["mask_water"] else 0)).eq(0))
        clear = clear.And(sat.bitwiseAnd(1 << 11).eq(0))
        optical = clear
        l2 = scene["product"] == "L2"
        if l2:
            aerosol = image.select("SR_QA_AEROSOL").toInt32()
            optical = (
                optical.And(aerosol.gte(0))
                .And(aerosol.bitwiseAnd(1).eq(0))
                .And(aerosol.rightShift(6).bitwiseAnd(3).lte(quality["max_aerosol_level"]))
            )
        masks = {}
        for i in range(2, 8):
            band = f"SR_B{i}" if l2 else f"B{i}"
            value = image.select(band)
            valid = optical.And(value.mask())
            if l2:
                valid = valid.And(value.gt(0))
            if quality["exclude_saturated"]:
                valid = valid.And(sat.bitwiseAnd(1 << (i - 1)).eq(0))
            masks[band] = valid
        if l2:
            thermal = clear.And(image.select("ST_B10").gt(0))
            for band, factor, threshold, lower in (
                ("ST_QA", 0.01, quality["max_st_qa_k"], False),
                ("ST_CDIST", 0.01, quality["min_cloud_distance_km"], True),
                ("ST_EMIS", 0.0001, quality["min_emissivity"], True),
                ("ST_EMSD", 0.0001, quality["max_emissivity_sd"], False),
            ):
                value = image.select(band)
                scaled = value.multiply(factor)
                thermal = thermal.And(value.gte(0)).And(
                    scaled.gte(threshold) if lower else scaled.lte(threshold)
                )
            if scene["processing_level"] != "L2SP":
                thermal = thermal.multiply(0)
            for band in ("ST_B10", "ST_QA", "ST_CDIST", "ST_EMIS", "ST_EMSD"):
                masks[band] = thermal
        else:
            for band in ("B10", "B11"):
                masks[band] = clear.And(image.select(band).gt(0))
        return masks

    def quality(self, scene, grid, quality):
        self.initialize()
        # Evaluate the exact downloaded grid, then apply the local QA rules.
        image = self._resampled(scene, quality).reproject(
            crs=grid.crs, crsTransform=list(grid.transform)[:6]
        )
        image = image.updateMask(image.neq(-9999))
        masks = self._valid_masks(image, scene, quality)
        optical_names = [f"SR_B{i}" if scene["product"] == "L2" else f"B{i}" for i in range(2, 8)]
        thermal_names = ["ST_B10"] if scene["product"] == "L2" else ["B10", "B11"]
        fractions = []
        for names, name in ((optical_names, "optical"), (thermal_names, "thermal")):
            valid = masks[names[0]]
            for band in names[1:]:
                valid = valid.And(masks[band])
            fractions.append(valid.rename(name + "_valid_fraction").unmask(0, False))
        stats = self._call(
            lambda: (
                fractions[0]
                .addBands(fractions[1])
                .reduceRegion(
                    reducer=self.ee.Reducer.mean(),
                    geometry=self.ee.Geometry(grid.geojson()),
                    crs=grid.crs,
                    crsTransform=list(grid.transform)[:6],
                    maxPixels=grid.width * grid.height * 2,
                )
                .getInfo()
            )
        )
        return {**stats, "quality_source": "gee_target_grid_qa"}

    def _resampled(self, scene, quality=None):
        image = self._image(scene)
        quality = self.quality_options if quality is None else quality
        bands = L2_BANDS if scene["product"] == "L2" else TOA_BANDS
        masks = self._valid_masks(image, scene, quality)
        result = None
        for band in bands:
            value = image.select(band)
            if band in masks:
                # Invalid/saturated neighbours must not contribute to interpolation.
                value = value.updateMask(masks[band]).resample("bilinear")
            # QA stays nearest-neighbour (the Earth Engine default).
            result = value if result is None else result.addBands(value)
        # Preserve extremes separately at nearest-neighbour resolution as evidence.
        evidence = [b for b in bands if b in masks]
        result = result.addBands(image.select(evidence).rename(["evidence_" + b for b in evidence]))
        return result.toFloat().unmask(-9999, sameFootprint=False)

    def fetch(self, scene, grid):
        self.initialize()
        bands = L2_BANDS if scene["product"] == "L2" else TOA_BANDS
        bands = [*bands, *["evidence_" + b for b in bands if "QA" not in b or b == "ST_QA"]]
        if grid.width * grid.height * len(bands) * 4 >= 30 * 1024**2:
            raise PermanentProviderError("Patch exceeds direct limit; use batch export")

        def download():
            url = self._resampled(scene).getDownloadURL(
                dict(
                    format="NPY",
                    crs=grid.crs,
                    crs_transform=list(grid.transform)[:6],
                    dimensions=[grid.width, grid.height],
                )
            )
            response = requests.get(url, timeout=120)
            response.raise_for_status()
            array = np.load(io.BytesIO(response.content), allow_pickle=False)
            return {b: np.where(array[b] == -9999, np.nan, array[b]) for b in bands}

        return self._call(download)

    def export_batch(self, scene, grid, description):
        """Submit or recover an idempotently named GCS export; caller persists task ID."""
        self.initialize()
        if not self.export_bucket:
            raise ValueError("Batch export requires provider.export_bucket")
        tasks = self._call(lambda: self.ee.batch.Task.list())
        states = [self._call(t.status) for t in tasks]
        existing = [
            s
            for s in states
            if s.get("description") == description
            and s.get("state") in {"READY", "RUNNING", "COMPLETED"}
        ]
        if existing:
            return existing[0]
        if sum(s.get("state") in {"READY", "RUNNING"} for s in states) >= self.max_active_tasks:
            raise TransientProviderError("Batch task quota reached; resume later")
        task = self.ee.batch.Export.image.toCloudStorage(
            image=self._resampled(scene),
            description=description,
            bucket=self.export_bucket,
            fileNamePrefix=description,
            crs=grid.crs,
            crsTransform=list(grid.transform)[:6],
            region=self.ee.Geometry(grid.geojson()),
            maxPixels=grid.width * grid.height * 2,
            fileFormat="GeoTIFF",
            formatOptions={"cloudOptimized": True, "noData": -9999},
        )
        self._call(task.start)
        return self._call(task.status)

    def fetch_batch(self, scene, grid):
        import json
        from hashlib import sha256

        import rasterio
        from google.cloud import storage

        from sardinia_fire.landsat import PROCESSING_VERSION

        key = sha256(
            json.dumps(
                [
                    scene["scene_id"],
                    grid.key,
                    self.quality_options,
                    PROCESSING_VERSION,
                    scene.get("product_generated"),
                ],
                sort_keys=True,
                default=str,
            ).encode()
        ).hexdigest()[:32]
        description = "sardinia_" + key
        status = self.export_batch(scene, grid, description)
        if status["state"] != "COMPLETED":
            raise TransientProviderError(f"Batch export {status['id']} pending; resume later")

        def collect():
            blob = (
                storage.Client(project=self.project)
                .bucket(self.export_bucket)
                .blob(description + ".tif")
            )
            content = blob.download_as_bytes(checksum="auto")
            bands = L2_BANDS if scene["product"] == "L2" else TOA_BANDS
            bands = [*bands, *["evidence_" + b for b in bands if "QA" not in b or b == "ST_QA"]]
            with rasterio.MemoryFile(content) as memory, memory.open() as dataset:
                if (dataset.width, dataset.height) != (grid.width, grid.height) or (
                    dataset.transform != grid.transform or str(dataset.crs) != grid.crs
                ):
                    raise ValueError("Exported grid mismatch")
                return {
                    b: np.where(a == -9999, np.nan, a)
                    for b, a in zip(bands, dataset.read(), strict=True)
                }

        return self._call(collect)
