"""Provider contract, bounded retries and an explicitly simulated offline provider."""

import threading
import time
from typing import Protocol

import numpy as np

from sardinia_fire.landsat.config import L2_BANDS, TOA_BANDS


class TransientProviderError(RuntimeError):
    """Safe to retry: transport failure, throttling or temporary server failure."""


class PermanentProviderError(RuntimeError):
    """Invalid request, credentials, permissions or exhausted local request budget."""


class Provider(Protocol):
    def search(self, collection, region, start, end, max_scenes): ...
    def quality(self, scene, grid, quality): ...
    def fetch(self, scene, grid): ...


class RequestBudget:
    def __init__(self, retries=3, min_interval_s=1.0, max_requests=1000, sleeper=time.sleep):
        if retries < 0 or min_interval_s < 0 or max_requests < 1:
            raise ValueError("Invalid provider budget")
        self.retries, self.interval, self.maximum = retries, min_interval_s, max_requests
        self.sleep = sleeper
        self.count, self.last = 0, 0.0
        self.lock = threading.Lock()

    def call(self, function):
        for attempt in range(self.retries + 1):
            with self.lock:
                if self.count >= self.maximum:
                    raise PermanentProviderError("Local request quota exhausted; resume later")
                self.sleep(max(0.0, self.interval - (time.monotonic() - self.last)))
                self.count += 1
                self.last = time.monotonic()
            try:
                return function()
            except TransientProviderError:
                if attempt == self.retries:
                    raise
                self.sleep(min(60.0, 2.0**attempt))


class SimulatedProvider:
    """Deterministic fixtures only; never represents observed Landsat availability."""

    def __init__(self, scenes=(), arrays=None):
        self.scenes = list(scenes)
        self.arrays = arrays or {}
        self.fetch_count = 0

    def search(self, collection, region, start, end, max_scenes):
        import pandas as pd

        result = [
            dict(s, simulated=True)
            for s in self.scenes
            if s["collection"] == collection
            and pd.Timestamp(start) <= pd.Timestamp(s["acquisition_time"]) < pd.Timestamp(end)
        ]
        if len(result) > max_scenes:
            raise PermanentProviderError("Scene limit exceeded; narrow search")
        return sorted(result, key=lambda s: s["scene_id"])

    def quality(self, scene, grid, quality):
        from sardinia_fire.landsat.processing import preprocess

        result = preprocess(self._arrays(scene, grid), scene, quality)
        return {
            "optical_valid_fraction": float(result["optical_valid"].mean()),
            "thermal_valid_fraction": float(result["thermal_valid"].mean()),
            "quality_source": "simulated_pixels",
        }

    def _arrays(self, scene, grid):
        if scene["scene_id"] in self.arrays:
            return {k: v.copy() for k, v in self.arrays[scene["scene_id"]].items()}
        bands = L2_BANDS if scene["product"] == "L2" else TOA_BANDS
        values = {b: (10000 if scene["product"] == "L2" else 0.25) for b in bands}
        values.update(
            QA_PIXEL=0,
            QA_RADSAT=0,
            SR_QA_AEROSOL=2,
            ST_B10=45000,
            ST_QA=100,
            ST_CDIST=500,
            ST_EMIS=9700,
            ST_EMSD=100,
            B10=305,
            B11=303,
        )
        return {b: np.full((grid.height, grid.width), values[b], dtype=np.float32) for b in bands}

    def fetch(self, scene, grid):
        self.fetch_count += 1
        return self._arrays(scene, grid)
