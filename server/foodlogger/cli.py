from __future__ import annotations

import argparse
import sys
from pathlib import Path

from foodlogger.config import get_config
from foodlogger.export import copy_export_into_hub, export_all, export_month
from foodlogger.server import serve


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="foodlogger", description="Garmin voice food logger")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("serve", help="Run the HTTPS-ready receiver on HTTP (put a tunnel in front)")

    exp = sub.add_parser("export", help="Write Health Hub JSONL under <out>/data/food/")
    exp.add_argument("--out", default="./export", help="Export directory")
    exp.add_argument("--month", help="YYYY-MM; default exports every month")

    commit = sub.add_parser(
        "commit-hub",
        help="Copy exported JSONL into a training-hub checkout (does not git commit)",
    )
    commit.add_argument("--hub", required=True, help="Path to a training-hub checkout")
    commit.add_argument("--export", default="./export", help="Directory previously written by export")

    args = parser.parse_args(argv)
    cfg = get_config()

    if args.cmd == "serve":
        serve(cfg)
        return

    if args.cmd == "export":
        out = Path(args.out)
        if args.month:
            path = export_month(cfg.food_dir, args.month, out)
            print(path)
        else:
            paths = export_all(cfg.food_dir, out)
            if not paths:
                print("no food JSONL files to export", file=sys.stderr)
            for path in paths:
                print(path)
        return

    if args.cmd == "commit-hub":
        hub = Path(args.hub)
        if not hub.is_dir():
            sys.exit(f"hub checkout not found: {hub}")
        copied = copy_export_into_hub(Path(args.export), hub)
        for path in copied:
            print(path)
        print("Copied JSONL into the hub checkout. Review, then commit in that private repo.")
        return
