"""Configuration contracts: portability, validation and legacy compatibility."""

import json
import os
import random
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import yaml

from sardinia_fire.utils.config import load_yaml
from sardinia_fire.utils.settings import load_settings, resolve_device, seed_random_generators

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def config_file(tmp_path):
    config = load_yaml(ROOT / "configs/project.yaml")
    directory = tmp_path / "configs"
    directory.mkdir()
    path = directory / "project.yaml"
    path.write_text(yaml.safe_dump(config), encoding="utf-8")
    return path


def rewrite(path, section, key, value):
    config = load_yaml(path)
    if section:
        config[section][key] = value
    else:
        config[key] = value
    path.write_text(yaml.safe_dump(config), encoding="utf-8")


def test_paths_independent_of_cwd_and_no_side_effects(config_file, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path.parent)
    settings = load_settings(config_file, environ={})
    assert settings.project_root == tmp_path
    assert settings.storage.data_root == tmp_path / "data"
    assert settings.storage.checkpoint_root == tmp_path / "outputs/checkpoints"
    assert settings.storage.log_root == tmp_path / "outputs/logs"
    assert not settings.storage.data_root.exists()
    assert not settings.storage.output_root.exists()
    assert settings.period.start.isoformat() == "2024-07-01"
    assert json.loads(json.dumps(settings.to_dict()))["runtime"]["seed"] == 42


def test_environment_precedence(config_file, tmp_path):
    env = {
        "SARDINIA_DATA_ROOT": str(tmp_path / "external data"),
        "SARDINIA_OUTPUT_ROOT": "results",
        "SARDINIA_CACHE_ROOT": "fast/cache",
        "SARDINIA_SEED": "17",
        "SARDINIA_DEVICE": "cuda:2",
        "FIRMS_MAP_KEY": "sentinel-secret-not-real",
    }
    settings = load_settings(config_file, environ=env)
    assert settings.storage.data_root == tmp_path / "external data"
    assert settings.storage.checkpoint_root == tmp_path / "results/checkpoints"
    assert settings.storage.log_root == tmp_path / "results/logs"
    assert settings.storage.cache_root == tmp_path / "fast/cache"
    assert settings.runtime.seed == 17
    assert settings.runtime.device == "cuda:2"
    assert "sentinel-secret" not in json.dumps(settings.to_dict())


def test_custom_output_children(config_file, tmp_path):
    rewrite(config_file, "storage", "checkpoint_root", "models/checkpoints")
    rewrite(config_file, "storage", "log_root", str(tmp_path / "external-logs"))
    settings = load_settings(config_file, environ={"SARDINIA_OUTPUT_ROOT": "results"})
    assert settings.storage.checkpoint_root == tmp_path / "results/models/checkpoints"
    assert settings.storage.log_root == tmp_path / "external-logs"


@pytest.mark.parametrize(("section", "key", "value"), [
    (None, "schema_version", 2),
    (None, "schema_version", True),
    (None, "typo", "ignored?"),
    (None, "sensors", []),
    (None, "sensors", ["MODIS_SP", "MODIS_SP"]),
    (None, "sensors", ["unknown"]),
    (None, "sensors", [{}]),
    (None, "region", None),
    ("storage", "data_root", ""),
    ("region", "bbox", [7, 40, 6, 41]),
    ("region", "bbox", [7, -100, 10, 41]),
    ("region", "bbox", [7, 40, float("nan"), 41]),
    ("region", "bbox", [7, 40, 10]),
    ("region", "name", ""),
    ("period", "start", "2025-01-01"),
    ("period", "start", "2024-02-30"),
    ("period", "start", "2024-07-01T00:00:00Z"),
    ("runtime", "seed", -1),
    ("runtime", "seed", True),
    ("runtime", "seed", 2**32),
    ("runtime", "device", "cuda:-1"),
    ("processing", "eps_space_m", 0),
    ("processing", "eps_time_h", float("inf")),
    ("processing", "coastal_buffer_m", -1),
    ("processing", "min_samples", 1.5),
    ("processing", "observation_group_minutes", False),
    ("processing", "implementation", "hdbscan"),
])
def test_invalid_settings_rejected(config_file, section, key, value):
    rewrite(config_file, section, key, value)
    with pytest.raises(ValueError):
        load_settings(config_file, environ={})


@pytest.mark.parametrize(("key", "value"), [
    ("SARDINIA_SEED", "1.5"),
    ("SARDINIA_SEED", "-1"),
    ("SARDINIA_SEED", "4294967296"),
    ("SARDINIA_DEVICE", "gpu"),
    ("SARDINIA_DATA_ROOT", ""),
])
def test_invalid_environment_rejected(config_file, key, value):
    with pytest.raises(ValueError):
        load_settings(config_file, environ={key: value})


def test_foreign_path_rejected(config_file):
    foreign = "/external/data" if os.name == "nt" else "C:/external/data"
    with pytest.raises(ValueError):
        load_settings(config_file, environ={"SARDINIA_DATA_ROOT": foreign})


def test_legacy_yaml_unchanged():
    paths = [p for p in (ROOT / "configs").rglob("*.yaml")
             if p.name not in {"project.yaml", "historical.yaml"} and p.parent.name != "landsat"]
    assert len(paths) == 5
    for path in paths:
        expected = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
        assert load_yaml(path) == expected


def test_yaml_loader_errors(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_yaml(tmp_path / "missing.yaml")
    path = tmp_path / "list.yaml"
    path.write_text("- not-a-mapping\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_yaml(path)


def test_device_resolution_without_gpu(monkeypatch):
    fake = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: False, device_count=lambda: 0))
    monkeypatch.setitem(sys.modules, "torch", fake)
    assert resolve_device("cpu") == "cpu"
    assert resolve_device("auto") == "cpu"
    with pytest.raises(RuntimeError, match="unavailable"):
        resolve_device("cuda")
    with pytest.raises(ValueError):
        resolve_device("gpu")


def test_device_indices(monkeypatch):
    fake = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: True, device_count=lambda: 2))
    monkeypatch.setitem(sys.modules, "torch", fake)
    assert resolve_device("auto") == "cuda"
    assert resolve_device("cuda:1") == "cuda:1"
    with pytest.raises(RuntimeError):
        resolve_device("cuda:2")


def test_no_torch_required_for_configuration(config_file, monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", None)
    assert load_settings(config_file, environ={}).runtime.device == "cpu"
    assert resolve_device("auto") == "cpu"
    with pytest.raises(RuntimeError, match="install the dl extra"):
        resolve_device("cuda")


def test_config_cli(config_file, tmp_path):
    env = {key: value for key, value in os.environ.items() if not key.startswith("SARDINIA_")}
    result = subprocess.run(
        [sys.executable, "-m", "sardinia_fire.utils.check_config", "--config", str(config_file),
         "--check-device"], cwd=tmp_path, env=env, capture_output=True, text=True, check=True,
    )
    assert json.loads(result.stdout)["resolved_device"] == "cpu"
    rewrite(config_file, "runtime", "seed", -1)
    result = subprocess.run(
        [sys.executable, "-m", "sardinia_fire.utils.check_config", "--config", str(config_file)],
        env=env, capture_output=True, text=True,
    )
    assert result.returncode == 2


def test_seed_applies_to_python_numpy_and_torch():
    import torch

    python_state, numpy_state = random.getstate(), np.random.get_state()
    try:
        with torch.random.fork_rng(devices=[]):
            seed_random_generators(17, include_torch=True)
            expected = (random.random(), np.random.random(), torch.rand(3))
            seed_random_generators(17, include_torch=True)
            assert random.random() == expected[0]
            assert np.random.random() == expected[1]
            assert torch.equal(torch.rand(3), expected[2])
    finally:
        random.setstate(python_state)
        np.random.set_state(numpy_state)
