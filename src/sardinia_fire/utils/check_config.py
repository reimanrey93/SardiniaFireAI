"""Validate/inspect central settings without data, network or GPU side effects."""

import argparse
import json

from sardinia_fire.utils.settings import load_settings, resolve_device


def main() -> None:
    """CLI entry point; nonzero exit status for invalid settings/devices."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="configs/project.yaml")
    parser.add_argument("--check-device", action="store_true")
    args = parser.parse_args()
    try:
        settings = load_settings(args.config)
        result = settings.to_dict()
        if args.check_device:
            result["resolved_device"] = resolve_device(settings.runtime.device)
    except (ValueError, OSError, RuntimeError) as error:
        parser.exit(2, f"Configuration error: {error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
