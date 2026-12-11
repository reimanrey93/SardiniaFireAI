"""Master catalog contracts, atomic stages, and future modality query interface."""

import hashlib
import json
import shutil
import tempfile
import time
from pathlib import Path
from typing import Protocol

import geopandas as gpd
import pandas as pd

PRIMARY_KEYS = {
    "detections": ["detection_id"], "cfva": ["fire_id"], "events": ["event_id"],
    "event_detections": ["detection_id"], "associations": ["event_id", "fire_id"],
    "snapshots": ["snapshot_id"], "snapshot_detections": ["snapshot_id", "detection_id"],
    "features": ["snapshot_id"], "labels": ["event_id"],
    "operational_events": ["operational_event_id"],
}
FOREIGN_KEYS = [
    ("event_detections", "detection_id", "detections", "detection_id"),
    ("event_detections", "event_id", "events", "event_id"),
    ("associations", "event_id", "events", "event_id"),
    ("associations", "fire_id", "cfva", "fire_id"),
    ("snapshots", "operational_event_id", "operational_events", "operational_event_id"),
    ("snapshot_detections", "snapshot_id", "snapshots", "snapshot_id"),
    ("snapshot_detections", "detection_id", "detections", "detection_id"),
    ("features", "snapshot_id", "snapshots", "snapshot_id"),
    ("labels", "event_id", "events", "event_id"),
    ("labels", "fire_id", "cfva", "fire_id"),
]


def validate_catalog(tables):
    for name, keys in PRIMARY_KEYS.items():
        table = tables[name]
        if table[keys].isna().any().any() or table.duplicated(keys).any():
            raise ValueError(f"Invalid primary key: {name}")
    for child, key, parent, parent_key in FOREIGN_KEYS:
        if not set(tables[child][key].dropna()) <= set(tables[parent][parent_key]):
            raise ValueError(f"Broken relationship: {child}.{key}")
    if set(tables["features"].snapshot_id) != set(tables["snapshots"].snapshot_id):
        raise ValueError("Missing snapshot features")
    if set(tables["snapshot_detections"].snapshot_id) != set(tables["snapshots"].snapshot_id):
        raise ValueError("Missing snapshot observations")
    if set(tables["event_detections"].detection_id) != set(tables["detections"].detection_id):
        raise ValueError("Missing event or noise membership")
    labels = tables["labels"]
    if labels.burned_area_ha.isna().any() or labels.burned_area_ha.le(0).any():
        raise ValueError("Invalid burned area label")
    selected = tables["associations"].loc[tables["associations"].selected_for_label]
    if not set(zip(labels.event_id, labels.fire_id, strict=True)) <= set(
            zip(selected.event_id, selected.fire_id, strict=True)):
        raise ValueError("Label lacks a selected candidate")
    if tables["snapshot_detections"].empty:
        return True
    detections = tables["detections"]
    times = pd.DataFrame({"detection_id": detections.detection_id,
                          "acquired": pd.to_datetime(detections.acq_datetime_utc, utc=True)})
    times["available"] = pd.to_datetime(
        detections.get("available_at", times.acquired), utc=True).fillna(times.acquired)
    members = tables["snapshot_detections"].merge(times, on="detection_id").merge(
        tables["snapshots"][["snapshot_id", "cutoff_utc"]], on="snapshot_id")
    if (members.available.gt(members.cutoff_utc) | members.acquired.gt(members.cutoff_utc)).any():
        raise ValueError("Future detection in catalog snapshot")
    return True


def file_hash(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stage_signature(config, inputs):
    payload = dict(config=config, inputs={str(Path(p).resolve()): file_hash(p)
                                          for p in sorted(map(Path, inputs))})
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def read_table(path):
    import pyarrow.parquet as pq

    metadata = pq.read_schema(path).metadata or {}
    return gpd.read_parquet(path) if b"geo" in metadata else pd.read_parquet(path)


def _rename_stage(source, destination):
    """Allow bounded Windows directory locks to clear without weakening atomicity.

    A handle on the directory itself produces error 32; an open descendant can
    instead produce error 5. Persistent ACL denial still fails after five tries.
    """
    for attempt in range(5):
        try:
            return source.rename(destination)
        except PermissionError as error:
            if getattr(error, "winerror", None) not in {5, 32} or attempt == 4:
                raise
            time.sleep(0.1 * 2**attempt)


def run_stage(root, name, signature, producer, resume=False, overwrite=False):
    """Publish a whole stage directory; validate cached contents before reusing."""
    root = Path(root)
    if Path(name).name != name or name in {"", ".", ".."}:
        raise ValueError("Stage name must be a single directory name")
    destination = root / name
    manifest_path = destination / "manifest.json"
    if destination.exists() and not overwrite:
        if not resume or not manifest_path.exists():
            raise FileExistsError(f"Existing or incomplete stage: {destination}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest["signature"] != signature:
            raise ValueError(f"Resume inputs/config changed: {name}")
        for filename, digest in manifest["files"].items():
            if file_hash(destination / filename) != digest:
                raise ValueError(f"Corrupted cached output: {filename}")
        return destination
    root.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{name}-", dir=root))
    failure = None
    try:
        producer(staging)
        manifest = dict(signature=signature, files={
            str(p.relative_to(staging)): file_hash(p) for p in staging.rglob("*") if p.is_file()})
        (staging / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        if destination.exists():
            # Explicit overwrite only; destination is a fixed child of the configured root.
            backup = root / f".{name}-backup"
            if backup.exists():
                raise FileExistsError(f"Recover previous backup first: {backup}")
            _rename_stage(destination, backup)
            try:
                _rename_stage(staging, destination)
            except BaseException:
                _rename_stage(backup, destination)
                raise
            shutil.rmtree(backup)
        else:
            _rename_stage(staging, destination)
    except BaseException as error:
        failure = error
        raise
    finally:
        try:
            if staging.exists():
                shutil.rmtree(staging)
        except OSError as cleanup_error:
            if failure is None:
                raise
            # A Windows handle can also prevent cleanup. Preserve the original
            # failure and the staging location instead of hiding its cause.
            failure.add_note(
                f"Stage cleanup failed ({type(cleanup_error).__name__}, "
                f"winerror={getattr(cleanup_error, 'winerror', None)}); "
                f"inspect retained staging directory: {staging}"
            )
    return destination


class ModalityProvider(Protocol):
    """Stage 4 extension: query metadata, not imagery acquisition in stage 3."""

    def query(self, *, operational_event_id: str, cutoff_utc: pd.Timestamp,
              roi_wkt: str, crs: str, search_start_utc: pd.Timestamp,
              search_end_utc: pd.Timestamp) -> pd.DataFrame: ...


def write_catalog(tables, directory):
    validate_catalog(tables)
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    schema = {}
    for name, table in tables.items():
        table.to_parquet(directory / f"{name}.parquet", index=False)
        schema[name] = dict(primary_key=PRIMARY_KEYS.get(name),
                            dtypes={col: str(dtype) for col, dtype in table.dtypes.items()},
                            crs=str(getattr(table, "crs", "")))
    (directory / "schema.json").write_text(json.dumps(schema, indent=2), encoding="utf-8")
