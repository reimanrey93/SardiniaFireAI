"""Independent, reproducible historical pipeline stages. No model training."""

import argparse
import json
import subprocess
import time
from importlib.metadata import version
from pathlib import Path

import geopandas as gpd
import pandas as pd
import yaml

from sardinia_fire.catalog import read_table, run_stage, stage_signature, write_catalog
from sardinia_fire.clustering.causal import replay
from sardinia_fire.clustering.historical import event_catalog, reconstruct
from sardinia_fire.evaluation.historical import associate
from sardinia_fire.features.historical import snapshot_features
from sardinia_fire.ingestion.cfva_history import consolidate_cfva
from sardinia_fire.ingestion.historical import acquire, consolidate
from sardinia_fire.ingestion.history import plan_download_windows

COMMANDS = ["acquire", "consolidate-firms", "consolidate-cfva", "retrospective",
            "incremental", "match", "features", "catalog", "audit"]


def load_config(path, start=None, end=None, root=None):
    path = Path(path).resolve()
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    cfg["start"] = str(start or cfg["start"])
    cfg["end"] = str(end or cfg["end"])
    plan_download_windows(cfg["start"], cfg["end"])
    base = path.parent
    paths = cfg["paths"]
    for key, value in paths.items():
        paths[key] = str((base / value).resolve())
    if root:
        paths["output"] = str(Path(root).resolve())
    paths["run"] = str(Path(paths["output"]) / f"{cfg['start']}_{cfg['end']}")
    return cfg


def execute(command, cfg, resume=False, overwrite=False, dry_run=False):
    if command == "all":
        return [execute(c, cfg, resume, overwrite, dry_run) for c in COMMANDS]
    paths = cfg["paths"]
    root = Path(paths["run"])
    raw = Path(paths["firms_raw"])
    cfva_raw = Path(paths["cfva_raw"])
    start, end = cfg["start"], cfg["end"]
    if dry_run:
        plan = dict(command=command, start=start, end=end, output=str(root / command),
                    sources=cfg["sources"], paths=paths, network=(command == "acquire"))
        print(json.dumps(plan, indent=2))
        return plan
    if command == "acquire":
        availability = (pd.read_csv(paths["availability"])
                        if paths.get("availability") and Path(paths["availability"]).exists()
                        else None)
        return acquire(start, end, raw, cfg["sources"], availability=availability,
                       resume=resume, overwrite=overwrite, **cfg.get("download", {}))
    filenames = {
        "detections": ("consolidate-firms", "detections"),
        "cfva": ("consolidate-cfva", "cfva"),
        "clustered": ("retrospective", "clustered"),
        "events": ("retrospective", "events"),
        "event_detections": ("retrospective", "event_detections"),
        "snapshots": ("incremental", "snapshots"),
        "snapshot_detections": ("incremental", "snapshot_detections"),
        "transitions": ("incremental", "transitions"),
        "operational_events": ("incremental", "operational_events"),
        "associations": ("match", "associations"), "labels": ("match", "labels"),
        "association_status": ("match", "association_status"),
        "features": ("features", "features"),
    }

    def location(name):
        stage, table = filenames[name]
        return root / stage / f"{table}.parquet"

    def read(name):
        return read_table(location(name))

    requirements = {
        "retrospective": ["detections"], "incremental": ["detections"],
        "match": ["clustered", "cfva"],
        "features": ["snapshots", "snapshot_detections", "detections"],
        "catalog": [n for n in filenames if n != "clustered"], "audit": [],
        "consolidate-firms": [], "consolidate-cfva": [],
    }
    inputs = [location(n) for n in requirements[command]]
    if command == "consolidate-firms":
        inputs = sorted(p for source in cfg["sources"] for p in raw.glob(f"{source}_*.csv"))
        # Daily cache filenames allow pruning unrelated years before opening CSVs.
        inputs = [p for p in inputs if len(p.stem[-10:]) != 10
                  or p.stem[-10:][4:5] != "-" or start <= p.stem[-10:] <= end]
        inputs += [Path(paths["boundary"])]
    if command == "catalog":
        inputs += sorted(raw.glob("inventory_*.csv"))
    if command == "consolidate-cfva":
        inputs = sorted(cfva_raw.glob("*.parquet"))
    if command == "audit":
        inputs = sorted((root / "catalog").glob("*.parquet"))
        inputs += sorted(p for p in root.glob("*/timing.json") if p.parent.name != "audit")
    code_inputs = sorted(Path(__file__).parent.rglob("*.py"))
    signature = stage_signature(cfg, inputs + code_inputs)

    def produce(directory):
        began = time.perf_counter()
        output = {}
        if command == "consolidate-firms":
            boundary_path = Path(paths["boundary"])
            boundary = (gpd.read_parquet(boundary_path) if boundary_path.suffix == ".parquet"
                        else gpd.read_file(boundary_path))
            output["detections"] = consolidate(inputs[:-1], boundary, start, end,
                                                cfg.get("coastal_buffer_m", 500))
        elif command == "consolidate-cfva":
            output["cfva"] = consolidate_cfva(inputs, start, end)
        elif command == "retrospective":
            clustered = reconstruct(read("detections"), **cfg["clustering"])
            output = dict(clustered=clustered, events=event_catalog(clustered),
                          event_detections=pd.DataFrame(clustered[
                              ["detection_id", "event_id", "cluster_id"]]))
        elif command == "incremental":
            until = pd.Timestamp(end, tz="UTC") + pd.Timedelta(days=1) - pd.Timedelta(nanoseconds=1)
            snaps, links, transitions = replay(read("detections"), until,
                                               **cfg["replay"], **cfg["clustering"])
            operational = transitions.loc[transitions.transition.eq("created"),
                                          ["event_id", "timestamp_utc"]].rename(columns={
                                              "event_id": "operational_event_id",
                                              "timestamp_utc": "created_at"})
            output = dict(snapshots=snaps, snapshot_detections=links, transitions=transitions,
                          operational_events=operational)
        elif command == "match":
            candidates, labels, status = associate(read("clustered"), read("cfva"),
                                                   **cfg["matching"])
            output = dict(associations=candidates, labels=labels, association_status=status)
        elif command == "features":
            output["features"] = snapshot_features(read("snapshots"),
                                                    read("snapshot_detections"), read("detections"))
        elif command == "catalog":
            output = {name: read(name) for name in requirements["catalog"]}
            inventories = [pd.read_csv(p).assign(inventory_file=p.name)
                           for p in sorted(raw.glob("inventory_*.csv"))]
            output["observation_inventory"] = (
                pd.concat(inventories, ignore_index=True) if inventories else
                pd.DataFrame(columns=["source", "date", "status", "records", "inventory_file"]))
            quality = []
            for name, table in output.items():
                for column in table.columns:
                    quality.append(dict(table=name, field=column, records=len(table),
                                        missing=int(table[column].isna().sum())))
            output["quality"] = pd.DataFrame(quality)
            write_catalog(output, directory)
            output = {}
        elif command == "audit":
            from sardinia_fire.historical_audit import audit
            audit(root / "catalog", directory, root)
        for name, table in output.items():
            table.to_parquet(directory / f"{name}.parquet", index=False)
        (directory / "timing.json").write_text(json.dumps({
            "stage": command, "elapsed_seconds": time.perf_counter()-began}), encoding="utf-8")
        git = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                             check=False, cwd=Path(__file__).parent)
        metadata = dict(config=cfg, signature=signature,
                        git_commit=git.stdout.strip() if git.returncode == 0 else None,
                        versions={name: version(name) for name in
                                  ["numpy", "pandas", "geopandas", "scikit-learn", "pyarrow"]})
        (directory / "run.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    return run_stage(root, command, signature, produce, resume, overwrite)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=[*COMMANDS, "all"])
    parser.add_argument("--config", default="configs/historical.yaml")
    parser.add_argument("--start", help="Inclusive UTC calendar date")
    parser.add_argument("--end", help="Inclusive UTC calendar date")
    parser.add_argument("--year", type=int)
    parser.add_argument("--month", type=int)
    parser.add_argument("--root", help="Override output root")
    parser.add_argument("--dry-run", action="store_true")
    policy = parser.add_mutually_exclusive_group()
    policy.add_argument("--resume", action="store_true")
    policy.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    if args.month and not args.year:
        parser.error("--month requires --year")
    if args.year and (args.start or args.end):
        parser.error("Use dates or year/month, not both")
    if args.year:
        start = pd.Timestamp(year=args.year, month=args.month or 1, day=1)
        end = start + (pd.offsets.MonthEnd(0) if args.month else pd.offsets.YearEnd(0))
        args.start, args.end = str(start.date()), str(end.date())
    cfg = load_config(args.config, args.start, args.end, args.root)
    execute(args.command, cfg, args.resume, args.overwrite, args.dry_run)


if __name__ == "__main__":
    main()
