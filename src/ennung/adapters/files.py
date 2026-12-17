"""File logic for the Finder adapter: matching, tidy plans, moves and undo files.

Pure Python with pathlib, so it tests on any machine. Nothing here deletes: the Finder adapter
sends deletes to the Trash through Finder itself.
"""

from __future__ import annotations

import contextlib
import fnmatch
import json
import shutil
import time
from pathlib import Path

# File type groups for "tidy by type". Anything else goes to "Other".
CATEGORIES: dict[str, set[str]] = {
    "Images": {".png", ".jpg", ".jpeg", ".gif", ".heic", ".webp", ".svg", ".tiff", ".bmp"},
    "Documents": {
        ".pdf", ".doc", ".docx", ".txt", ".md", ".rtf", ".pages", ".key", ".numbers",
        ".xls", ".xlsx", ".csv", ".ppt", ".pptx", ".odt",
    },
    "Archives": {".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar"},
    "Installers": {".dmg", ".pkg", ".app"},
    "Audio": {".mp3", ".wav", ".m4a", ".aac", ".flac", ".aiff"},
    "Video": {".mp4", ".mov", ".mkv", ".avi", ".webm"},
    "Code": {".py", ".js", ".ts", ".json", ".yaml", ".yml", ".html", ".css", ".sh", ".ipynb"},
}  # fmt: skip

UNDO_DIR = Path.home() / ".ennung" / "undo"


def expand(path: str) -> Path:
    return Path(path).expanduser()


def category(path: Path) -> str:
    ext = path.suffix.lower()
    for name, exts in CATEGORIES.items():
        if ext in exts:
            return name
    return "Other"


def matches(folder: Path, pattern: str = "*") -> list[Path]:
    """Visible files (not folders) directly in `folder` whose names match `pattern`."""
    if not folder.is_dir():
        raise FileNotFoundError(f"no folder at {folder}")
    return sorted(
        p
        for p in folder.iterdir()
        if p.is_file() and not p.name.startswith(".") and fnmatch.fnmatch(p.name, pattern)
    )


def free_name(target: Path, taken: set[Path] | frozenset[Path] = frozenset()) -> Path:
    """`target`, or `name 2.ext`, `name 3.ext`… if that name exists or is already planned."""
    candidate, n = target, 2
    while candidate.exists() or candidate in taken:
        candidate = target.with_name(f"{target.stem} {n}{target.suffix}")
        n += 1
    return candidate


def _plan(pairs: list[tuple[Path, Path]]) -> list[tuple[Path, Path]]:
    taken: set[Path] = set()
    plan = []
    for src, dest in pairs:
        dest = free_name(dest, taken)
        taken.add(dest)
        plan.append((src, dest))
    return plan


def tidy_plan(folder: Path) -> list[tuple[Path, Path]]:
    """Moves that sort the folder's loose files into type folders. Nothing moves yet."""
    return _plan([(f, folder / category(f) / f.name) for f in matches(folder)])


def move_plan(sources: list[Path], destination: Path) -> list[tuple[Path, Path]]:
    return _plan([(src, destination / src.name) for src in sources])


def describe(plan: list[tuple[Path, Path]], limit: int = 15) -> str:
    if not plan:
        return "nothing to move"
    home = str(Path.home())
    lines = [
        f"  {str(s).replace(home, '~')} -> {str(d.parent).replace(home, '~')}/"
        for s, d in plan[:limit]
    ]
    if len(plan) > limit:
        lines.append(f"  … and {len(plan) - limit} more")
    return f"{len(plan)} file(s) to move:\n" + "\n".join(lines)


def apply_moves(plan: list[tuple[Path, Path]], undo_dir: Path | None = None) -> Path:
    """Do the moves and write an undo file first, so a crash midway can still be undone."""
    undo_dir = undo_dir or UNDO_DIR
    undo_dir.mkdir(parents=True, exist_ok=True)
    undo_file = undo_dir / f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 10**6}.json"
    undo_file.write_text(json.dumps([[str(d), str(s)] for s, d in plan], indent=1))
    for src, dest in plan:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dest))
    return undo_file


def latest_undo(undo_dir: Path | None = None) -> Path | None:
    undo_dir = undo_dir or UNDO_DIR
    files = sorted(undo_dir.glob("*.json")) if undo_dir.is_dir() else []
    return files[-1] if files else None


def undo(undo_file: Path) -> tuple[int, list[str]]:
    """Move files back. Returns (moved count, problems). Never overwrites an existing file."""
    moves = json.loads(undo_file.read_text())
    moved, problems = 0, []
    for now_at, was_at in moves:
        src, dest = Path(now_at), Path(was_at)
        if not src.exists():
            problems.append(f"missing: {src}")
            continue
        if dest.exists():
            problems.append(f"something already at {dest}; left {src} where it is")
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dest))
        moved += 1
        folder = src.parent  # an empty type folder ("Images", "Other"…) that a tidy made
        if folder.parent == dest.parent and folder.name in (*CATEGORIES, "Other"):
            with contextlib.suppress(OSError):
                folder.rmdir()  # only succeeds when empty
    undo_file.rename(undo_file.with_suffix(".done"))
    return moved, problems
