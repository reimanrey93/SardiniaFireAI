import copy
import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from sardinia_fire.catalog import file_hash, run_stage
from sardinia_fire.landsat.config import DEFAULTS


def recovery_module(name="recover_landsat_real"):
    script = Path(__file__).resolve().parents[1] / f"scripts/evaluation/{name}.py"
    spec = importlib.util.spec_from_file_location("landsat_recovery", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_landsat_recovery_verifies_then_rejects_corrupted_parquet(tmp_path):
    def produce(folder):
        pd.DataFrame({"scene_id": ["example"]}).to_parquet(folder / "scenes.parquet")

    directory = run_stage(tmp_path, "inventory", "signature", produce)
    recovery = recovery_module()
    assert recovery.verify_stage(directory)["files"] == 1
    (directory / "scenes.parquet").write_bytes(b"corrupted")
    with pytest.raises(ValueError, match="Checksum mismatch"):
        recovery.verify_stage(directory)


def test_landsat_recovery_decodes_parquet_even_with_matching_hash(tmp_path):
    path = tmp_path / "broken.parquet"
    path.write_bytes(b"not a parquet file")
    (tmp_path / "manifest.json").write_text(json.dumps({
        "signature": "test", "files": {path.name: file_hash(path)},
    }))
    with pytest.raises(ValueError):
        recovery_module().verify_stage(tmp_path)


def test_landsat_recovery_rejects_manifest_escape_and_network(tmp_path):
    (tmp_path / "manifest.json").write_text(json.dumps({
        "signature": "test", "files": {"../outside": "invalid"},
    }))
    recovery = recovery_module()
    with pytest.raises(ValueError, match="escapes stage"):
        recovery.verify_stage(tmp_path)
    with pytest.raises(RuntimeError, match="forbids provider"):
        recovery.NoNetwork().fetch()


def test_landsat_independent_masks_check_quality_and_modality_selection():
    raw = {f"SR_B{i}": np.full((1, 6), 10000.0) for i in range(2, 8)}
    raw.update({name: np.full((1, 6), value) for name, value in {
        "QA_PIXEL": 0, "QA_RADSAT": 0, "SR_QA_AEROSOL": 2, "ST_B10": 45000,
        "ST_QA": 100, "ST_CDIST": 500, "ST_EMIS": 9700, "ST_EMSD": 100,
    }.items()})
    raw["QA_PIXEL"][0, 1] = 8  # Cloud excludes both modalities.
    raw["QA_RADSAT"][0, 2] = 2  # Only blue saturated.
    raw["SR_QA_AEROSOL"][0, 3] = 1  # Optical fill does not exclude thermal.
    raw["ST_QA"][0, 4] = 501  # Thermal uncertainty > 5 K.
    raw["ST_EMIS"][0, 5] = 5999  # Thermal emissivity < 0.6.
    metadata = dict(product="L2", processing_level="L2SP",
                    selected_optical=True, selected_thermal=True)
    quality = copy.deepcopy(DEFAULTS["quality"])
    check = recovery_module("validate_landsat_real").independent_validity
    masks = check(raw, metadata, quality)
    np.testing.assert_array_equal(masks["blue"], [[True, False, False, False, True, True]])
    np.testing.assert_array_equal(masks["red"], [[True, False, True, False, True, True]])
    np.testing.assert_array_equal(masks["lst_k"], [[True, False, True, True, False, False]])
    metadata["selected_optical"] = False
    assert not check(raw, metadata, quality)["red"].any()
    assert check(raw, metadata, quality)["lst_k"].any()
