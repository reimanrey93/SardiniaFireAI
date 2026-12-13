"""Synthetic identity checks; these fixtures are not real satellite validation."""

import json

import pandas as pd
import pytest

from scripts.evaluation import validate_landsat_real as audit


@pytest.mark.parametrize("corruption", [
    "none", "duplicate_asset", "unselected", "duplicate_selection", "event",
    "cutoff", "acquisition", "unknown_scene", "snapshot_event",
])
def test_real_audit_checks_identity_before_reading_pixels(tmp_path, monkeypatch, corruption):
    row = dict(snapshot_id="snapshot", window="pre_30d", scene_id="scene", grid_id="grid",
               event_id="event", acquisition_time="2024-07-01T00:00:00Z", relative_path="asset")
    metadata = dict(row, simulated=False, cutoff_time="2024-07-02T00:00:00Z")
    assets = pd.DataFrame([row])
    selection = pd.DataFrame([dict(row, selected=True)])
    snapshots = pd.DataFrame([dict(snapshot_id="snapshot", operational_event_id="event",
                                   cutoff_utc=metadata["cutoff_time"])])
    scenes = pd.DataFrame([dict(scene_id="scene", simulated=False)])
    if corruption == "duplicate_asset":
        assets = pd.concat([assets, assets], ignore_index=True)
    elif corruption == "unselected":
        selection["selected"] = False
    elif corruption == "duplicate_selection":
        selection = pd.concat([selection, selection], ignore_index=True)
    elif corruption == "event":
        metadata["event_id"] = "wrong-event"
    elif corruption == "cutoff":
        metadata["cutoff_time"] = "2024-07-03T00:00:00Z"
    elif corruption == "acquisition":
        metadata["acquisition_time"] = "2024-06-30T00:00:00Z"
    elif corruption == "unknown_scene":
        scenes["scene_id"] = "another-scene"
    elif corruption == "snapshot_event":
        snapshots["operational_event_id"] = "wrong-event"

    folder = tmp_path / "preprocess" / "asset"
    folder.mkdir(parents=True)
    (folder / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    (folder.parent / "run.json").write_text(
        json.dumps(dict(config=dict(paths=dict(catalog=str(tmp_path / "catalog"))))),
        encoding="utf-8",
    )
    tables = {
        "assets.parquet": assets, "selection.parquet": selection,
        "snapshots.parquet": snapshots, "scenes.parquet": scenes,
        "downloads.parquet": pd.DataFrame([
            dict(scene_id="scene", grid_id="grid", cache_path="cache")
        ]),
    }
    monkeypatch.setattr(audit, "validate_outputs", lambda _: None)
    monkeypatch.setattr(audit.pd, "read_parquet", lambda path: tables[path.name])

    class PixelsReached(Exception):
        pass

    def read_pixels(_):
        raise PixelsReached

    monkeypatch.setattr(audit, "read_bands", read_pixels)
    with pytest.raises(PixelsReached if corruption == "none" else AssertionError):
        audit.validate_real(tmp_path, tmp_path / "audit")
