"""Command line entry point: `spendlens --version`, `spendlens info`."""

import argparse
import os

from spendlens import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="spendlens", description="SpendLens command line.")
    parser.add_argument("--version", action="version", version=f"spendlens {__version__}")
    subcommands = parser.add_subparsers(dest="command")
    subcommands.add_parser("info", help="Show the version and environment settings.")
    return parser


def info() -> str:
    env = os.getenv("SPENDLENS_ENV", "dev")
    data_dir = os.getenv("SPENDLENS_DATA_DIR", "./data")
    return f"spendlens {__version__} | env={env} | data_dir={data_dir}"


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "info":
        print(info())
        return 0
    build_parser().print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
