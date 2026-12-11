"""Verify existing Landsat artifacts and optionally finish local stages, without network.

Writes a new evidence directory; never overwrites original logs or valid stages.
"""

import argparse
import json
import platform
import subprocess
import time
from pathlib import Path

import numpy as np
import pandas as pd

from sardinia_fire.catalog import file_hash
from sardinia_fire.landsat.cli import execute, run_root
from sardinia_fire.landsat.config import load_config
from sardinia_fire.landsat.spatial import validate_raster


def verify_stage(directory):
    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if not manifest.get("files"):
        raise ValueError(f"Empty manifest: {directory}")
    total = 0
    for name, expected in manifest["files"].items():
        path = directory / name
        if not path.resolve().is_relative_to(directory.resolve()):
            raise ValueError("Manifest path escapes stage")
        if file_hash(path) != expected:
            raise ValueError(f"Checksum mismatch: {path}")
        total += path.stat().st_size
        if path.suffix == ".parquet":
            pd.read_parquet(path)
        elif path.suffix == ".tif":
            validate_raster(path)
        elif path.suffix == ".npz":
            with np.load(path, allow_pickle=False) as archive:
                for band in archive.files:
                    archive[band]  # Decode every member and verify ZIP CRC.
    return dict(files=len(manifest["files"]), bytes=total, signature=manifest["signature"])


class NoNetwork:
    def __getattr__(self, name):
        raise RuntimeError(f"Recovery forbids provider access: {name}")


def recover(config_path, evidence, resume=False):
    evidence = Path(evidence)
    evidence.mkdir(parents=True, exist_ok=False)
    config = load_config(config_path)
    root = run_root(config)
    report = dict(
        config_path=str(Path(config_path).resolve()), config_sha256=file_hash(config_path),
        root=str(root), event_id=config["event_id"], python=platform.python_version(),
        git_commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        resume_requested=resume, remote_requests=0, stages={}, caches=[], errors=[],
        started_utc=pd.Timestamp.now(tz="UTC").isoformat(),
    )
    began = time.perf_counter()
    try:
        # Collect all access/integrity failures before considering any processing.
        for stage in ("inventory", "select", "audit", "download"):
            try:
                report["stages"][stage] = verify_stage(root / stage)
                saved = json.loads((root / stage / "run.json").read_text(encoding="utf-8"))
                if saved["config"] != config:
                    raise ValueError(f"Saved configuration mismatch: {stage}")
            except (OSError, ValueError) as error:
                report["errors"].append(dict(
                    stage=stage, type=type(error).__name__, message=str(error),
                    winerror=getattr(error, "winerror", None),
                ))
        if report["errors"]:
            raise ValueError("Upstream artifacts inaccessible or invalid; no stages executed")
        report["catalog"] = verify_stage(config["paths"]["catalog"])
        downloads = pd.read_parquet(root / "download/downloads.parquet")
        selection = pd.read_parquet(root / "select/selection.parquet")
        scenes = pd.read_parquet(root / "inventory/scenes.parquet")
        if scenes.empty or scenes.simulated.isna().any() or scenes.simulated.any():
            raise ValueError("Recovery requires nonempty, verified real scene provenance")
        chosen = selection.loc[selection.selected]
        keys = ["scene_id", "grid_id"]
        if set(map(tuple, chosen[keys].values)) != set(map(tuple, downloads[keys].values)):
            raise ValueError("Selected scene/download coverage mismatch")
        for row in downloads.to_dict("records"):
            cache = Path(row["cache_path"])
            checked = verify_stage(cache)
            request = json.loads((cache / "request.json").read_text(encoding="utf-8"))
            if request["scene_id"] != row["scene_id"] or request.get("simulated") is not False:
                raise ValueError("Cache scene/provenance mismatch")
            grids = chosen.loc[
                chosen.scene_id.eq(row["scene_id"]) & chosen.grid_id.eq(row["grid_id"]),
                "grid_json",
            ]
            if any(json.loads(grid) != request["grid"] for grid in grids):
                raise ValueError("Cache grid mismatch")
            report["caches"].append({**row, **checked})
        report["selection"] = selection.to_dict("records")
        for stage in ("preprocess", "features", "visualize"):
            folder = root / stage
            # stat propagates permission errors; only an absent directory is pending.
            try:
                folder.stat()
            except FileNotFoundError:
                if not resume:
                    report["stages"][stage] = dict(status="pending")
                    continue
                started = time.perf_counter()
                execute(stage, config, provider=NoNetwork(), resume=True)
                report["stages"][stage] = dict(
                    **verify_stage(folder), status="completed_now",
                    seconds=time.perf_counter() - started,
                )
            else:
                report["stages"][stage] = dict(**verify_stage(folder), status="reused")
                saved = json.loads((folder / "run.json").read_text(encoding="utf-8"))
                if saved["config"] != config:
                    raise ValueError(f"Saved configuration mismatch: {stage}")
        if resume:
            report["validated_files"] = len(execute("validate", config, provider=NoNetwork()))
        report["status"] = "verified" if not resume else "technically_complete"
    except Exception as error:
        report["status"] = "blocked"
        report["errors"].append(dict(type=type(error).__name__, message=str(error)))
    finally:
        report["seconds"] = time.perf_counter() - began
        (evidence / "recovery.json").write_text(
            json.dumps(report, indent=2, default=str), encoding="utf-8"
        )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--evidence", required=True)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    result = recover(args.config, args.evidence, args.resume)
    print(json.dumps({k: result[k] for k in ("status", "root", "errors", "seconds")}, indent=2))
    raise SystemExit(1 if result["status"] == "blocked" else 0)
