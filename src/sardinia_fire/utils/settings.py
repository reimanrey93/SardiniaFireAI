"""Validated project settings, independent of the legacy experiment YAML loader."""

import math
import os
import random
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path, PureWindowsPath
from typing import Any

from sardinia_fire.utils.config import load_yaml

FIRMS_PRODUCTS = frozenset({
    "VIIRS_SNPP_SP", "VIIRS_NOAA20_SP", "VIIRS_NOAA21_SP", "MODIS_SP",
})


@dataclass(frozen=True)
class StorageSettings:
    """Resolved paths; loading settings never creates these directories."""

    data_root: Path
    output_root: Path
    checkpoint_root: Path
    cache_root: Path
    log_root: Path


@dataclass(frozen=True)
class RegionSettings:
    """Study region and geographic bounding box (west, south, east, north)."""

    name: str
    country: str
    crs_geographic: str
    crs_projected: str
    bbox: tuple[float, float, float, float]


@dataclass(frozen=True)
class PeriodSettings:
    """Inclusive calendar-date bounds, not ignition timestamps."""

    start: date
    end: date


@dataclass(frozen=True)
class ProcessingSettings:
    """Parameters already used by the FIRMS pipeline."""

    eps_space_m: float = 1500.0
    eps_time_h: float = 24.0
    min_samples: int = 3
    coastal_buffer_m: float = 500.0
    observation_group_minutes: int = 30
    implementation: str = "sparse"


@dataclass(frozen=True)
class RuntimeSettings:
    """Requested runtime; device availability is checked explicitly, not at load."""

    seed: int = 42
    device: str = "cpu"


@dataclass(frozen=True)
class ProjectSettings:
    """Versioned configuration containing no provider credentials."""

    schema_version: int
    project_root: Path
    storage: StorageSettings
    region: RegionSettings
    period: PeriodSettings
    sensors: tuple[str, ...]
    processing: ProcessingSettings
    runtime: RuntimeSettings

    def to_dict(self) -> dict[str, Any]:
        """Return a serializable resolved configuration for experiment metadata."""
        def convert(value: Any) -> Any:
            if isinstance(value, (Path, date)):
                return str(value)
            if isinstance(value, dict):
                return {key: convert(item) for key, item in value.items()}
            if isinstance(value, (tuple, list)):
                return [convert(item) for item in value]
            return value

        return convert(asdict(self))


def _mapping(value: Any, name: str, allowed: set[str]) -> dict:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise ValueError(f"{name} must be a mapping with string keys")
    if set(value) - allowed:
        raise ValueError(f"Unknown field in {name}")
    return value


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a nonempty string")
    return value.strip()


def _integer(value: Any, name: str, minimum: int, maximum: int | None = None) -> int:
    if type(value) is not int or value < minimum or (maximum is not None and value > maximum):
        raise ValueError(f"{name} must be an integer in the allowed range")
    return value


def _number(value: Any, name: str, minimum: float, *, strict: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number")
    value = float(value)
    if not math.isfinite(value) or value < minimum or (strict and value == minimum):
        raise ValueError(f"{name} is outside the allowed range")
    return value


def _path(value: Any, base: Path, name: str) -> Path:
    raw = _text(value, name)
    # Reject paths from a different OS rather than silently creating misleading folders.
    if os.name != "nt" and (PureWindowsPath(raw).drive or "\\" in raw):
        raise ValueError(f"{name} uses Windows path syntax on this platform")
    path = Path(raw).expanduser()
    if os.name == "nt" and path.drive and not path.is_absolute():
        raise ValueError(f"{name} must not be drive-relative")
    if os.name == "nt" and path.root and not path.drive:
        raise ValueError(f"{name} must not be rooted without a drive")
    return (path if path.is_absolute() else base / path).resolve()


def _date(value: Any, name: str) -> date:
    if type(value) is date:
        return value
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError(f"{name} must be an ISO calendar date")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{name} must be a valid calendar date") from None


def load_settings(
    path: str | Path = "configs/project.yaml",
    *,
    environ: Mapping[str, str] | None = None,
) -> ProjectSettings:
    """Load schema v1; explicit environment variables override YAML storage/runtime.

    Relative project_root is anchored to the YAML's directory. Data/output/cache
    are relative to project_root; checkpoints/logs are relative to output_root.
    An explicit environ mapping makes resolution deterministic in tests/batch jobs.
    Legacy files should continue to use load_yaml, without translation or mutation.
    """
    source = Path(path).resolve()
    env = os.environ if environ is None else environ
    config = _mapping(load_yaml(source), "project", {
        "schema_version", "project_root", "storage", "region", "period",
        "sensors", "processing", "runtime",
    })
    version = _integer(config.get("schema_version"), "schema_version", 1, 1)
    root = _path(config.get("project_root", "."), source.parent, "project_root")
    paths = _mapping(config.get("storage", {}), "storage", {
        "data_root", "output_root", "cache_root", "checkpoint_root", "log_root",
    })

    def root_path(key: str, default: str) -> Path:
        variable = f"SARDINIA_{key.upper()}"
        return _path(env.get(variable, paths.get(key, default)), root, key)

    data_root = root_path("data_root", "data")
    output_root = root_path("output_root", "outputs")
    storage = StorageSettings(
        data_root=data_root,
        output_root=output_root,
        checkpoint_root=_path(paths.get("checkpoint_root", "checkpoints"),
                              output_root, "checkpoint_root"),
        cache_root=root_path("cache_root", "cache"),
        log_root=_path(paths.get("log_root", "logs"), output_root, "log_root"),
    )
    region = _mapping(config.get("region"), "region", {
        "name", "country", "crs_geographic", "crs_projected", "bbox",
    })
    bbox = region.get("bbox")
    if not isinstance(bbox, list) or len(bbox) != 4:
        raise ValueError("region.bbox must contain west, south, east, north")
    west, south, east, north = (
        _number(value, "region.bbox", -180) for value in bbox
    )
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError("Invalid region.bbox geographic bounds")
    region_settings = RegionSettings(
        **{key: _text(region.get(key), f"region.{key}") for key in (
            "name", "country", "crs_geographic", "crs_projected",
        )},
        bbox=(west, south, east, north),
    )
    period = _mapping(config.get("period"), "period", {"start", "end"})
    start, end = (_date(period.get(key), f"period.{key}") for key in ("start", "end"))
    if start > end:
        raise ValueError("period.start must be <= period.end")
    sensors = config.get("sensors")
    if (not isinstance(sensors, list) or not sensors
            or any(not isinstance(sensor, str) for sensor in sensors)):
        raise ValueError("sensors must be a nonempty list of product names")
    if len(set(sensors)) != len(sensors) or set(sensors) - FIRMS_PRODUCTS:
        raise ValueError("sensors contains duplicate or unsupported FIRMS products")
    process = _mapping(config.get("processing", {}), "processing", {
        "eps_space_m", "eps_time_h", "min_samples", "coastal_buffer_m",
        "observation_group_minutes", "implementation",
    })
    processing = ProcessingSettings(
        eps_space_m=_number(process.get("eps_space_m", 1500), "eps_space_m", 0, strict=True),
        eps_time_h=_number(process.get("eps_time_h", 24), "eps_time_h", 0, strict=True),
        min_samples=_integer(process.get("min_samples", 3), "min_samples", 1),
        coastal_buffer_m=_number(process.get("coastal_buffer_m", 500), "coastal_buffer_m", 0),
        observation_group_minutes=_integer(process.get("observation_group_minutes", 30),
                                           "observation_group_minutes", 1),
        implementation=_text(process.get("implementation", "sparse"), "implementation"),
    )
    if processing.implementation not in {"dense", "sparse"}:
        raise ValueError("implementation must be dense or sparse")
    runtime = _mapping(config.get("runtime", {}), "runtime", {"seed", "device"})
    seed = runtime.get("seed", 42)
    if "SARDINIA_SEED" in env:
        if not re.fullmatch(r"\d+", env["SARDINIA_SEED"]):
            raise ValueError("SARDINIA_SEED must be a nonnegative integer")
        seed = int(env["SARDINIA_SEED"])
    seed = _integer(seed, "seed", 0, 2**32 - 1)
    device = _text(env.get("SARDINIA_DEVICE", runtime.get("device", "cpu")), "device")
    if not re.fullmatch(r"cpu|auto|cuda(?::\d+)?", device):
        raise ValueError("device must be cpu, auto, cuda or cuda:N")
    return ProjectSettings(version, root, storage, region_settings, PeriodSettings(start, end),
                           tuple(sensors), processing, RuntimeSettings(seed, device))


def resolve_device(requested: str) -> str:
    """Resolve availability lazily; explicit CUDA never silently falls back to CPU."""
    if not re.fullmatch(r"cpu|auto|cuda(?::\d+)?", requested):
        raise ValueError("Invalid device")
    if requested == "cpu":
        return "cpu"
    try:
        import torch
    except ImportError:
        if requested == "auto":
            return "cpu"
        raise RuntimeError("CUDA requested; install the dl extra with a suitable PyTorch build") \
            from None
    available = torch.cuda.is_available()
    if requested == "auto":
        return "cuda" if available else "cpu"
    index = int(requested.split(":")[1]) if ":" in requested else 0
    if not available or index >= torch.cuda.device_count():
        raise RuntimeError("Requested CUDA device is unavailable")
    return requested


def seed_random_generators(seed: int, *, include_torch: bool = False) -> None:
    """Apply an explicit run seed; never change global RNG state at import/load.

    Call before constructing models. CUDA determinism also depends on kernels and
    hardware; this function does not promise bitwise reproducibility across devices.
    """
    import numpy as np

    seed = _integer(seed, "seed", 0, 2**32 - 1)
    if include_torch:
        # Check the optional dependency before partially modifying RNG state.
        import torch

        torch.manual_seed(seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)
    random.seed(seed)
    np.random.seed(seed)
