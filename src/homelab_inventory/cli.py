import argparse
import os
import sys
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

import requests
import yaml
from dotenv import load_dotenv

from . import build, store
from .collectors import COLLECTORS, CONTAINER_SOURCES
from .diagram import write
from .diagram.layout import NodeError
from .run import run


def chosen_sources(config) -> list[str]:
    """Sources to read: every configured one, but only one container source."""
    containers = [name for name in CONTAINER_SOURCES if name in config]
    pick = config.get("container_source")
    if pick is None and len(containers) > 1:
        raise SystemExit(f"config.yml: set container_source to one of {', '.join(containers)}")
    if pick is not None and pick not in CONTAINER_SOURCES:
        raise SystemExit(
            f"config.yml: container_source must be one of {', '.join(CONTAINER_SOURCES)}"
        )
    if pick is not None and pick not in config:
        raise SystemExit(f"config.yml: container_source is {pick} but it has no section")
    return [
        n for n in COLLECTORS if n in config and (n not in CONTAINER_SOURCES or n == (pick or n))
    ]


def collect(docs: Path, env, session_factory, now: str) -> list[str]:
    config = yaml.safe_load((docs / "inventory/config.yml").read_text()) or {}
    target = docs / "generated/inventory.json"
    sources = {
        name: partial(function, config[name] or {}, env, session_factory())
        for name, function in COLLECTORS.items()
        if name in chosen_sources(config)
    }
    inventory, problems = run(
        sources,
        store.load(target),
        config.get("public_names") or {},
        now,
        config.get("private_ranges") or [],
    )
    store.save(target, inventory)
    return problems


def main() -> None:
    parser = argparse.ArgumentParser(prog="homelab-inventory")
    commands = parser.add_subparsers(dest="command", required=True)
    sub = commands.add_parser("collect", help="Read the homelab and write inventory.json")
    sub.add_argument("--docs", type=Path, required=True, help="your homelab folder")
    sub.add_argument("--env-file", type=Path, help="default: .env")
    for name, text in (
        ("render", "Write the pages and diagram from the saved inventory.json"),
        ("run", "collect, then render"),
    ):
        more = commands.add_parser(name, help=text)
        more.add_argument("--docs", type=Path, required=True, help="your homelab folder")
        if name == "run":
            more.add_argument("--env-file", type=Path, help="default: .env")
    share = commands.add_parser("share", help="Write redacted copies of the diagram to send")
    share.add_argument("--docs", type=Path, required=True, help="your homelab folder")
    share.add_argument("--out", type=Path, required=True, help="folder for the copies")
    share.add_argument(
        "--keep",
        action="append",
        default=[],
        choices=["addresses", "public-names"],
        help="do not remove these",
    )
    share.add_argument(
        "--hide", action="append", default=[], choices=["machine-names"], help="also remove these"
    )
    args = parser.parse_args()

    if args.command == "share":
        try:
            problems = write.share(args.docs, args.out, args.keep, args.hide)
        except (NodeError, OSError) as error:
            problems = [f"share: not written: {error}"]
        for problem in problems:
            print(f"warning: {problem}", file=sys.stderr)
        sys.exit(1 if problems else 0)

    problems = []
    if args.command != "render":
        # udmp loads a .env of its own on import, so a named file has to override it.
        load_dotenv(args.env_file or Path(".env"), override=args.env_file is not None)
        now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
        problems = collect(args.docs, os.environ, requests.Session, now)
    if args.command != "collect":
        errors, warnings = build.render(args.docs)
        for warning in warnings:
            print(f"warning: {warning}", file=sys.stderr)
        problems += errors
    for problem in problems:
        print(f"warning: {problem}", file=sys.stderr)
    sys.exit(1 if problems else 0)
