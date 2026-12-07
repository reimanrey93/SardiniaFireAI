"""Credentials are injected, not embedded in YAML or error messages."""

from pathlib import Path
from subprocess import run

import pytest

from sardinia_fire.ingestion.firms import get_map_key
from sardinia_fire.utils.credentials import require_env_secret


def test_firms_key_contract(monkeypatch):
    monkeypatch.setenv("FIRMS_MAP_KEY", "  sentinel-not-a-real-key  ")
    assert get_map_key() == "sentinel-not-a-real-key"
    monkeypatch.setenv("FIRMS_MAP_KEY", "  ")
    with pytest.raises(RuntimeError, match="^FIRMS_MAP_KEY is not configured$"):
        get_map_key()


def test_future_provider_and_missing_secret():
    assert require_env_secret("OTHER_API_TOKEN", environ={"OTHER_API_TOKEN": "test"}) == "test"
    with pytest.raises(RuntimeError, match="OTHER_API_TOKEN is not configured"):
        require_env_secret("OTHER_API_TOKEN", environ={})
    with pytest.raises(ValueError, match="Invalid credential environment variable name"):
        require_env_secret("value-that-must-not-be-reflected", environ={})


def test_ignored_runtime_and_secret_paths():
    root = Path(__file__).resolve().parents[1]
    paths = [".env", ".env.local", "credentials/google.json", "secrets/key.json",
             "application_default_credentials.json", "data/example.tif", "outputs/run.json",
             "cache/example.npy", "checkpoints/model.pt", "logs/run.log", "scratch.tmp"]
    result = run(["git", "check-ignore", "--stdin", "-z"],
                 input=("\0".join(paths) + "\0").encode(),
                 cwd=root, capture_output=True, check=True)
    assert set(result.stdout.decode().rstrip("\0").split("\0")) == set(paths)
    result = run(["git", "check-ignore", "--no-index", ".env.example"],
                 cwd=root, capture_output=True, text=True)
    assert result.returncode == 1
