"""Command line: ennung run | plan | doctor | eval | apps | mode.

Day 1: `run` listens on push-to-talk and prints the transcript and tool call with timings;
`plan` sends typed text to the command model. Nothing is executed until the gate lands.
"""

from __future__ import annotations

import argparse
import os
import platform
import sys
import time

from ennung import __version__, config
from ennung.safety.levels import Mode


def _on_mac() -> bool:
    return platform.system() == "Darwin" and platform.machine() == "arm64"


def _go_offline() -> None:
    # Models must already be downloaded; Hugging Face then reads only from its local cache.
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"


def _timed_load(label: str, load) -> float:
    print(f"loading {label}...", end=" ", flush=True)
    start = time.perf_counter()
    load()
    seconds = time.perf_counter() - start
    print(f"{seconds:.1f} s")
    return seconds


def cmd_run(args: argparse.Namespace) -> int:
    cfg = config.load()
    print(f"EnNunG {__version__} | mode: {cfg.mode} | hotkey: hold {cfg.hotkey}")
    if not _on_mac():
        print("EnNunG listens on an Apple silicon Mac only. `ennung doctor` shows what's missing.")
        return 1
    if args.offline or cfg.offline:
        _go_offline()
        print("Offline: models load from the local cache only.")

    from ennung.audio.hotkey import HotkeyTap, check_permissions
    from ennung.audio.recorder import Recorder
    from ennung.brain.router import CommandModel
    from ennung.listen import Listener
    from ennung.stt.parakeet import ParakeetSTT

    try:
        check_permissions()
    except PermissionError as e:
        print(e)
        return 1
    stt = ParakeetSTT(cfg.stt_model)
    brain = CommandModel(cfg.command_model)
    listener = Listener(Recorder(), stt, brain, config.LOG_DIR / "latency.jsonl")
    try:  # load on the listener's worker thread, where every command will run
        listener.worker.submit(_timed_load, f"speech model ({cfg.stt_model})", stt.load).result()
        listener.worker.submit(
            _timed_load, f"command model ({cfg.command_model})", brain.load
        ).result()
    except RuntimeError as e:
        print(f"\n{e}")
        return 1
    print("Ready. Hold Right Option and speak; release to see the tool call. Ctrl+C quits.")
    try:
        HotkeyTap(listener.on_action).run()
    except PermissionError as e:
        print(e)
        return 1
    except KeyboardInterrupt:
        print("\nbye")
    return 0


def cmd_plan(args: argparse.Namespace) -> int:
    """Typed command straight to the command model: tests the brain without the mic."""
    cfg = config.load()
    if not _on_mac():
        print("The command model runs on an Apple silicon Mac only.")
        return 1
    if args.offline or cfg.offline:
        _go_offline()
    from ennung.brain.router import CommandModel

    brain = CommandModel(cfg.command_model)
    try:
        _timed_load(f"command model ({cfg.command_model})", brain.load)
    except RuntimeError as e:
        print(f"\n{e}")
        return 1
    start = time.perf_counter()
    call, raw = brain.plan(" ".join(args.text))
    ms = (time.perf_counter() - start) * 1000
    if call is None:
        print(f"no tool call; model said: {raw.strip()[:300]}")
    else:
        print(f"tool call: {call.pretty()}")
    print(f"plan {ms:.0f} ms")
    return 0 if call else 1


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

    plan = sub.add_parser("plan", help="send a typed command to the command model")
    plan.add_argument("text", nargs="+", help='e.g. ennung plan "open my downloads folder"')
    plan.add_argument("--offline", action="store_true", help="load models from the cache only")
    plan.set_defaults(func=cmd_plan)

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
