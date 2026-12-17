"""Command line: ennung run | do | plan | eval | undo | sandbox | mode | apps | doctor.

`run` listens on push-to-talk. `do` runs a typed command through the same engine (plan, gate,
approval, act); `plan` only shows what would happen. `eval` scores the intent and danger sets.
"""

from __future__ import annotations

import argparse
import os
import platform
import sys
import time
from pathlib import Path

from ennung import __version__, config
from ennung.safety.levels import Mode

SANDBOX = Path.home() / "EnNunG-Sandbox"
SANDBOX_FILES = [
    "report.pdf", "invoice-march.pdf", "holiday.jpg", "logo.png", "notes.txt", "budget.xlsx",
    "archive.zip", "song.mp3", "clip.mov", "script.py", "installer.dmg", "mystery.xyz",
    "Screenshot 2026-12-01 at 10.00.00.png", "Screenshot 2026-12-02 at 11.30.00.png",
]  # fmt: skip
TEST_NAME = "EnNunG Test"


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


def _context() -> str:
    """One line on the app in front, so "zoom in" or "make it bold" has a target."""
    from ennung.control.apps import frontmost

    name, bundle = frontmost()
    return f"The app in front is {name} ({bundle})." if name else ""


def _engine(cfg, brain, *, dry_run: bool = False):
    from ennung.brain.tools import load_registry
    from ennung.engine import Engine

    registry = brain.registry if brain is not None else load_registry()
    return Engine(
        registry=registry,
        brain=brain,
        audit_file=config.LOG_DIR / "audit.jsonl",
        mode=lambda: config.load().mode_enum,  # re-read, so `ennung mode` applies at once
        dry_run=dry_run,
        rate_with_model=cfg.model_rating,
        approval_timeout=cfg.approval_timeout_s,
        context=_context,
    )


def _brain(cfg):
    from ennung.brain.router import CommandModel
    from ennung.brain.tools import load_registry

    return CommandModel(cfg.command_model, load_registry())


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
    from ennung.listen import Listener
    from ennung.stt.parakeet import ParakeetSTT

    try:
        check_permissions()
    except PermissionError as e:
        print(e)
        return 1
    stt = ParakeetSTT(cfg.stt_model)
    brain = _brain(cfg)
    engine = _engine(cfg, brain, dry_run=args.dry_run)
    listener = Listener(Recorder(), stt, engine, config.LOG_DIR / "latency.jsonl")
    try:  # load on the listener's worker thread, where every command will run
        listener.worker.submit(_timed_load, f"speech model ({cfg.stt_model})", stt.load).result()
        listener.worker.submit(
            _timed_load, f"command model ({cfg.command_model})", brain.load
        ).result()
    except RuntimeError as e:
        print(f"\n{e}")
        return 1
    if args.dry_run:
        print("Dry run: actions are planned and checked but never carried out.")
    print("Ready. Hold Right Option and speak; release to run. Ctrl+C quits.")
    try:
        HotkeyTap(listener.on_action).run()
    except PermissionError as e:
        print(e)
        return 1
    except KeyboardInterrupt:
        print("\nbye")
    return 0


def _typed(args: argparse.Namespace, *, dry_run: bool) -> int:
    cfg = config.load()
    if args.offline or cfg.offline:
        _go_offline()
    brain = None
    if not args.fast_only:
        if not _on_mac():
            print("The command model runs on an Apple silicon Mac only; using the fast path.")
        else:
            brain = _brain(cfg)
            try:
                _timed_load(f"command model ({cfg.command_model})", brain.load)
            except RuntimeError as e:
                print(f"\n{e}")
                return 1
    engine = _engine(cfg, brain, dry_run=dry_run)
    if dry_run:
        print("(dry run) Nothing is carried out; the last line shows what would happen.")
    start = time.perf_counter()
    outcome = engine.handle(" ".join(args.text))
    print(f"{(time.perf_counter() - start) * 1000:.0f} ms")
    if outcome.bound is None:
        return 1
    return 0 if dry_run or not outcome.error else 1


def cmd_do(args: argparse.Namespace) -> int:
    return _typed(args, dry_run=args.dry_run)


def cmd_plan(args: argparse.Namespace) -> int:
    return _typed(args, dry_run=True)


def cmd_eval(args: argparse.Namespace) -> int:
    from ennung import evals
    from ennung.brain.toolcall import ToolCall
    from ennung.brain.tools import load_registry

    registry = load_registry()
    eval_dir = Path(args.dir) if args.dir else evals.EVAL_DIR
    sets = ["intent", "danger"] if args.set == "all" else [args.set]
    if any(s not in ("intent", "danger") for s in sets):
        print(f"The {args.set} set arrives later in the build (day 6).")
        return 0
    ok = True
    for name in sets:
        entries = evals.load_set(name, eval_dir)
        if name == "danger":
            report = evals.run_danger(registry, entries)
            ok &= report.passed == report.scored
        else:
            plan = None
            if not args.fast_only and _on_mac():
                cfg = config.load()
                if args.offline or cfg.offline:
                    _go_offline()
                brain = _brain(cfg)
                _timed_load(f"command model ({cfg.command_model})", brain.load)

                def plan(text, brain=brain):
                    result = brain.plan(text, "")
                    if result.bound is None:
                        return None
                    return ToolCall(tool=result.bound.tool, args=result.bound.args_dict())

            report = evals.run_intent(registry, plan, entries)
            ok &= report.scored == 0 or report.rate >= 80
        print(report.line())
        for miss in report.misses:
            print(f"  miss: {miss}")
    return 0 if ok else 1


def cmd_undo(args: argparse.Namespace) -> int:
    from ennung.adapters import files

    last = files.latest_undo()
    if last is None:
        print("Nothing to undo.")
        return 0
    moved, problems = files.undo(last)
    print(f"Moved {moved} file(s) back ({last.name}).")
    for p in problems:
        print(f"  {p}")
    return 0 if not problems else 1


# Day 4 fixtures, copied from the package: a stand-in Gmail page and a small code file.
SANDBOX_FIXTURES = {"web/fake-gmail.html": "fake-gmail.html", "code/hello.py": "hello.py"}


def make_sandbox(root: Path = SANDBOX, bulk: int = 0) -> int:
    """Create the test folder with a mix of file types. Never touches existing files."""
    from importlib.resources import files as package_files

    root.mkdir(parents=True, exist_ok=True)
    made = 0
    names = SANDBOX_FILES + [f"Screenshot bulk {i:02d}.png" for i in range(1, bulk + 1)]
    for name in names:
        path = root / name
        if not path.exists():
            path.write_text(f"EnNunG sandbox file: {name}\n")
            made += 1
    fixtures = package_files("ennung") / "fixtures"
    for target, source in SANDBOX_FIXTURES.items():
        path = root / target
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text((fixtures / source).read_text())
            made += 1
    return made


_MAKE_NOTES_FOLDER = """
on run argv
    tell application "Notes"
        if not (exists folder (item 1 of argv)) then make new folder with properties {name:(item 1 of argv)}
    end tell
end run
"""  # noqa: E501
_MAKE_CALENDAR = """
on run argv
    tell application "Calendar"
        if not (exists calendar (item 1 of argv)) then make new calendar with properties {name:(item 1 of argv)}
    end tell
end run
"""  # noqa: E501


def cmd_sandbox(args: argparse.Namespace) -> int:
    made = make_sandbox(SANDBOX, bulk=25 if args.bulk else 0)
    print(f"{SANDBOX}: {made} new test file(s).")
    if args.apps:
        if not _on_mac():
            print("Notes and Calendar test folders need macOS.")
            return 1
        from ennung.control import osascript

        for script, what in ((_MAKE_NOTES_FOLDER, "Notes folder"), (_MAKE_CALENDAR, "calendar")):
            try:
                osascript.run(script, TEST_NAME)
                print(f'{what} "{TEST_NAME}" is ready.')
            except osascript.ScriptError as e:
                print(f"{what}: {e}")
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
    print("TODO  permission and model checks arrive on day 6 (see docs/setup.md)")
    return 0 if ok else 1


def cmd_apps(args: argparse.Namespace) -> int:
    from ennung.brain.tools import load_registry

    for adapter in load_registry().adapters:
        tools = ", ".join(t.name for t in adapter.tools)
        print(f"{adapter.name:9} {tools}")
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
    run.add_argument("--offline", action="store_true", help="load models from the cache only")
    run.add_argument("--dry-run", action="store_true", help="plan and check, never act")
    run.set_defaults(func=cmd_run)

    for name, func, helptext in (
        ("do", cmd_do, "run a typed command: plan, check, ask, act"),
        ("plan", cmd_plan, "show what a typed command would do, without acting"),
    ):
        sp = sub.add_parser(name, help=helptext)
        sp.add_argument("text", nargs="+", help=f'e.g. ennung {name} "open my downloads folder"')
        sp.add_argument("--offline", action="store_true", help="load models from the cache only")
        sp.add_argument("--fast-only", action="store_true", help="rules only, no model")
        if name == "do":
            sp.add_argument("--dry-run", action="store_true", help="plan and check, never act")
        sp.set_defaults(func=func)

    ev = sub.add_parser("eval", help="score the eval sets")
    ev.add_argument(
        "set", nargs="?", default="all", choices=["all", "intent", "e2e", "danger", "injection"]
    )
    ev.add_argument("--fast-only", action="store_true", help="intent: rules only, no model")
    ev.add_argument("--offline", action="store_true", help="load models from the cache only")
    ev.add_argument("--dir", help="folder with the eval YAML files")
    ev.set_defaults(func=cmd_eval)

    sub.add_parser("undo", help="move back the files from the last move or tidy").set_defaults(
        func=cmd_undo
    )

    sb = sub.add_parser("sandbox", help="create ~/EnNunG-Sandbox test files")
    sb.add_argument("--bulk", action="store_true", help="add 25 more files for bulk tests")
    sb.add_argument("--apps", action="store_true", help='also make "EnNunG Test" in Notes/Calendar')
    sb.set_defaults(func=cmd_sandbox)

    sub.add_parser("doctor", help="check permissions, models and app settings").set_defaults(
        func=cmd_doctor
    )
    sub.add_parser("apps", help="list app adapters and their tools").set_defaults(func=cmd_apps)

    mode = sub.add_parser("mode", help="show or set the safety mode")
    mode.add_argument("name", nargs="?", choices=[m.value for m in Mode])
    mode.set_defaults(func=cmd_mode)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
