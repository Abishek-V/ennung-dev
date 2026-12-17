"""Command line: ennung run | doctor | eval | apps | mode.

Day-one skeleton. Each command prints what it will do once built, so the CLI shape,
packaging and tests are settled before any model or macOS code lands.
"""

from __future__ import annotations

import argparse
import platform
import sys

from ennung import __version__, config
from ennung.safety.levels import Mode


def cmd_run(args: argparse.Namespace) -> int:
    cfg = config.load()
    print(f"EnNunG {__version__} | mode: {cfg.mode} | hotkey: hold {cfg.hotkey}")
    if args.offline or cfg.offline:
        print("Offline mode: network access will be blocked once models are downloaded.")
    # Day 1: hotkey -> mic -> Parakeet transcript -> Qwen3.5-4B tool call, with timings.
    print("Not built yet. Day 1 wires up: hotkey, mic, Parakeet, Qwen3.5-4B, latency log.")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    ok = True
    if platform.system() != "Darwin":
        print(f"FAIL  macOS required (found {platform.system()})")
        ok = False
    else:
        print(f"OK    macOS {platform.mac_ver()[0]}")
    if platform.machine() != "arm64":
        print(f"FAIL  Apple silicon required for MLX (found {platform.machine()})")
        ok = False
    if sys.version_info[:2] != (3, 12):
        major, minor = sys.version_info[:2]
        print(f"FAIL  Python 3.12 required (found {major}.{minor})")
        ok = False
    # Day 6: microphone, Accessibility, Input Monitoring, Automation per app,
    # Calendars, model files, Chrome's "Allow JavaScript from Apple Events".
    print("TODO  permission and model checks arrive on day 6")
    return 0 if ok else 1


def cmd_eval(args: argparse.Namespace) -> int:
    # Day 2 onward: intent, end-to-end, danger and injection sets; one results table.
    print(f"Not built yet. Will run the '{args.set}' eval set from evals/.")
    return 0


def cmd_apps(args: argparse.Namespace) -> int:
    from importlib.metadata import entry_points

    found = sorted(ep.name for ep in entry_points(group="ennung.adapters"))
    print("Adapters: " + (", ".join(found) if found else "none registered yet"))
    return 0


def cmd_mode(args: argparse.Namespace) -> int:
    cfg = config.load()
    if args.name is None:
        print(cfg.mode)
        return 0
    cfg.mode = Mode(args.name).value
    config.save(cfg)
    print(f"Mode set to {cfg.mode}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ennung", description="Control your Mac by voice.")
    p.add_argument("--version", action="version", version=f"ennung {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="start listening")
    run.add_argument("--offline", action="store_true", help="block all network access")
    run.set_defaults(func=cmd_run)

    sub.add_parser("doctor", help="check permissions, models and app settings").set_defaults(
        func=cmd_doctor
    )

    ev = sub.add_parser("eval", help="run the eval harness")
    ev.add_argument(
        "set", nargs="?", default="all", choices=["all", "intent", "e2e", "danger", "injection"]
    )
    ev.set_defaults(func=cmd_eval)

    sub.add_parser("apps", help="list installed app adapters").set_defaults(func=cmd_apps)

    mode = sub.add_parser("mode", help="show or set the safety mode")
    mode.add_argument("name", nargs="?", choices=[m.value for m in Mode])
    mode.set_defaults(func=cmd_mode)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
