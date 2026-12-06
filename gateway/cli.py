#!/usr/bin/env python3
"""Unified CLI entrypoint for SPARK (Signal Pattern Analysis & Real-time Kinetics)."""

from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import sys
from collections.abc import Sequence

OPTIONAL_MODULES = (
    ("numpy", "core"),
    ("reportlab", "core"),
    ("bleak", "core"),
    ("tensorflow", "ml"),
    ("xgboost", "ml"),
    ("shap", "ml"),
)


def get_package_version() -> str:
    """Return the installed SPARK package version."""
    try:
        return importlib.metadata.version("spark")
    except importlib.metadata.PackageNotFoundError:
        return "0.1.0"


def collect_environment_status() -> dict[str, object]:
    """Inspect Python runtime and installed SPARK dependency tiers without heavy imports."""
    modules = {
        name: {
            "tier": tier,
            "available": importlib.util.find_spec(name) is not None,
        }
        for name, tier in OPTIONAL_MODULES
    }
    return {
        "package": "spark",
        "version": get_package_version(),
        "python": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "modules": modules,
    }


def _dispatch_module_main(prog_name: str, module_name: str, passthrough: list[str]) -> int:
    """Invoke a target gateway module's main() with forwarded CLI arguments."""
    module = importlib.import_module(module_name)
    original_argv = sys.argv
    try:
        sys.argv = [prog_name, *passthrough]
        module.main()
    finally:
        sys.argv = original_argv
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level SPARK CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="spark",
        description="SPARK — Signal Pattern Analysis & Real-time Kinetics CLI.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {get_package_version()}",
    )
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser(
        "gateway",
        add_help=False,
        help="Run the gateway ingestion pipeline (BLE / Serial / Replay / Null).",
    )
    subparsers.add_parser(
        "server",
        add_help=False,
        help="Start the local REST API & Layer 3 display server.",
    )
    subparsers.add_parser(
        "status",
        help="Show installed SPARK runtime and optional ML module availability.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Dispatch SPARK CLI subcommands."""
    parser = build_parser()
    args_list = list(sys.argv[1:] if argv is None else argv)

    if not args_list:
        parser.print_help()
        return 0

    known, remaining = parser.parse_known_args(args_list)
    if known.command == "gateway":
        return _dispatch_module_main("spark gateway", "gateway.main", remaining)
    if known.command == "server":
        return _dispatch_module_main("spark server", "gateway.server", remaining)
    if known.command == "status":
        if remaining:
            parser.error(f"Unrecognized arguments for status: {' '.join(remaining)}")
        status = collect_environment_status()
        print(f"SPARK v{status['version']} (Python {status['python']})")
        modules = status["modules"]
        assert isinstance(modules, dict)
        for name, info in modules.items():
            state = "installed" if info["available"] else "missing"
            print(f"  - {name:<10} [{info['tier']}] {state}")
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
