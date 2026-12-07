"""Bounded Landsat acquisition and local scientific processing commands."""

import argparse
import json
import time
from hashlib import sha256
from pathlib import Path

import pandas as pd

from sardinia_fire.catalog import run_stage, stage_signature
from sardinia_fire.landsat import PROCESSING_VERSION
from sardinia_fire.landsat.config import load_config, validate
from sardinia_fire.landsat.pipeline import (
    download,
    extract,
    inventory,
    preprocess_selected,
)
from sardinia_fire.landsat.reporting import (
    availability_audit,
    validate_outputs,
    visualize_assets,
)
from sardinia_fire.landsat.scenes import select_scenes

COMMANDS = [
    "inventory",
    "select",
    "audit",
    "download",
    "preprocess",
    "features",
    "visualize",
    "validate",
]


def run_root(config):
    signature = sha256(json.dumps(config, sort_keys=True, default=str).encode()).hexdigest()[:16]
    return Path(config["paths"]["output"]) / config["mode"] / signature


def make_provider(config):
    options = config["provider"]
    if options["kind"] == "gee":
        from sardinia_fire.landsat.gee import GEEProvider

        return GEEProvider(**options, quality=config["quality"])
    if options["kind"] == "simulated":
        from sardinia_fire.landsat.provider import SimulatedProvider

        scenes = json.loads(Path(config["paths"]["scenes"]).read_text(encoding="utf-8"))
        return SimulatedProvider(scenes)
    raise ValueError("Unknown provider")


def execute(command, config, provider=None, dry_run=False, resume=False, overwrite=False):
    validate(config)
    if command not in [*COMMANDS, "all"]:
        raise ValueError("Unknown command")
    root = run_root(config)
    if dry_run:
        plan = dict(
            commands=COMMANDS if command == "all" else [command],
            root=str(root),
            mode=config["mode"],
            provider=config["provider"]["kind"],
            availability_policy=config["availability_policy"],
            limit_events=config["limit_events"],
            patch_size=config["patch_size"],
            workers=config["workers"],
            network_actions_executed=False,
        )
        print(json.dumps(plan, indent=2))
        return plan
    if command == "all":
        provider = provider or make_provider(config)
        return [execute(c, config, provider, resume=resume, overwrite=overwrite) for c in COMMANDS]
    if command == "validate":
        files = validate_outputs(root)
        print(f"Validated {len(files)} artifacts by checksum")
        return files
    catalog = Path(config["paths"]["catalog"])
    code = sorted(Path(__file__).parent.glob("*.py"))
    inputs = code + [
        catalog / f"{n}.parquet" for n in ("snapshots", "snapshot_detections", "detections")
    ]
    dependencies = dict(
        inventory=[],
        select=["inventory"],
        audit=["inventory", "select"],
        download=["select"],
        preprocess=["select", "download"],
        features=["preprocess"],
        visualize=["preprocess", "features"],
    )
    for stage in dependencies[command]:
        if not (root / stage / "manifest.json").exists():
            raise FileNotFoundError(f"Run {stage} first")
        inputs.extend(p for p in (root / stage).rglob("*") if p.is_file())
    if config["paths"].get("scenes"):
        inputs.append(Path(config["paths"]["scenes"]))
    if command == "audit":
        inputs += [
            p
            for n in ("labels", "associations", "event_detections")
            if (p := catalog / f"{n}.parquet").exists()
        ]
    if command == "preprocess":
        cached = pd.read_parquet(root / "download" / "downloads.parquet")
        for path in cached.cache_path:
            inputs.extend(p for p in Path(path).glob("*") if p.is_file())
    signature = stage_signature(config, inputs)

    def produce(directory):
        began = time.perf_counter()
        if command == "inventory":
            scenes, coverage = inventory(config, provider or make_provider(config))
            scenes.to_parquet(directory / "scenes.parquet", index=False)
            coverage.to_parquet(directory / "coverage.parquet", index=False)
        elif command == "select":
            selected = select_scenes(pd.read_parquet(root / "inventory" / "scenes.parquet"), config)
            selected.to_parquet(directory / "selection.parquet", index=False)
        elif command == "audit":
            availability_audit(
                pd.read_parquet(root / "select" / "selection.parquet"),
                pd.read_parquet(root / "inventory" / "coverage.parquet"),
                config,
                directory,
            )
        elif command == "download":
            downloaded = download(
                pd.read_parquet(root / "select" / "selection.parquet"),
                config,
                provider or make_provider(config),
            )
            downloaded.to_parquet(directory / "downloads.parquet", index=False)
        elif command == "preprocess":
            assets = preprocess_selected(
                pd.read_parquet(root / "select" / "selection.parquet"),
                pd.read_parquet(root / "download" / "downloads.parquet"),
                config,
                directory,
            )
            assets.to_parquet(directory / "assets.parquet", index=False)
        elif command == "features":
            features, temporal = extract(
                pd.read_parquet(root / "preprocess" / "assets.parquet"),
                root / "preprocess",
                directory,
                config,
            )
            features.to_parquet(directory / "features.parquet", index=False)
            temporal.to_parquet(directory / "temporal.parquet", index=False)
        elif command == "visualize":
            visualize_assets(
                pd.read_parquet(root / "preprocess" / "assets.parquet"),
                root / "preprocess",
                root / "features",
                directory,
            )
        (directory / "run.json").write_text(
            json.dumps(
                dict(
                    config=config,
                    signature=signature,
                    processing_version=PROCESSING_VERSION,
                    elapsed_seconds=time.perf_counter() - began,
                ),
                default=str,
                indent=2,
            ),
            encoding="utf-8",
        )

    try:
        return run_stage(root, command, signature, produce, resume, overwrite)
    except Exception as error:
        root.mkdir(parents=True, exist_ok=True)
        # Deliberately no exception text: transport exceptions may contain signed URLs.
        with (root / "errors.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(
                json.dumps(
                    dict(
                        stage=command,
                        error_type=type(error).__name__,
                        timestamp=pd.Timestamp.now(tz="UTC").isoformat(),
                    )
                )
                + "\n"
            )
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=[*COMMANDS, "all"])
    parser.add_argument("--config", default="configs/landsat/early.yaml")
    parser.add_argument("--year", type=int)
    parser.add_argument("--start")
    parser.add_argument("--end")
    parser.add_argument("--event-id")
    parser.add_argument("--horizon", type=float, choices=[0, 6, 12, 24, 48])
    parser.add_argument("--patch-size", type=int, choices=[64, 128, 256])
    parser.add_argument("--sensor", type=int, nargs="+", choices=[8, 9], dest="sensors")
    parser.add_argument("--product", nargs="+", choices=["L2", "TOA"], dest="products")
    parser.add_argument("--workers", type=int)
    parser.add_argument("--limit-events", type=int)
    parser.add_argument("--download-mode", choices=["direct", "batch"])
    parser.add_argument("--availability-policy", choices=["verified", "acquisition_proxy"])
    parser.add_argument("--dry-run", action="store_true")
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument("--resume", action="store_true")
    flags.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    if args.year and (args.start or args.end):
        parser.error("Choose --year or --start/--end")
    if args.year:
        args.start, args.end = f"{args.year}-01-01", f"{args.year}-12-31"
    overrides = {
        k: v
        for k, v in vars(args).items()
        if k not in {"command", "config", "year", "dry_run", "resume", "overwrite"}
    }
    config = load_config(args.config, overrides)
    execute(
        args.command, config, dry_run=args.dry_run, resume=args.resume, overwrite=args.overwrite
    )


if __name__ == "__main__":
    main()
