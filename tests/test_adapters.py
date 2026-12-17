from datetime import date, datetime

import pytest

from ennung.adapters import files
from ennung.adapters.calendar import parse_day, parse_start
from ennung.adapters.finder import FinderAdapter, FolderArgs, MoveArgs
from ennung.adapters.menu import split_path
from ennung.adapters.notes import to_html
from ennung.adapters.terminal import last_lines
from ennung.control.apps import real_name

THU = date(2026, 12, 17)  # a Thursday


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(files, "UNDO_DIR", tmp_path / "undo")
    root = tmp_path / "sb"
    root.mkdir()
    for name in ["a.pdf", "b.jpg", "c.zip", "d.py", "e.xyz", ".hidden"]:
        (root / name).write_text(name)
    (root / "Images").mkdir()
    (root / "Images" / "b.jpg").write_text("already here")
    return root


def test_tidy_dry_run_then_move_then_undo(sandbox):
    finder = FinderAdapter()
    args = FolderArgs(folder=str(sandbox))
    preview = finder.execute("finder.tidy", args, dry_run=True).message
    assert preview.startswith("5 file(s) to move") and (sandbox / "a.pdf").exists()
    assert finder.affected_count("finder.tidy", args) == 5

    finder.execute("finder.tidy", args)
    assert (sandbox / "Documents" / "a.pdf").exists()
    assert (sandbox / "Images" / "b 2.jpg").exists()  # never overwrites
    assert (sandbox / "Other" / "e.xyz").exists()
    assert (sandbox / ".hidden").exists()  # hidden files stay put

    moved, problems = files.undo(files.latest_undo())
    assert moved == 5 and problems == []
    assert (sandbox / "a.pdf").exists() and (sandbox / "b.jpg").read_text() == "b.jpg"
    assert files.latest_undo() is None  # undo file marked done
    assert not (sandbox / "Documents").exists()  # empty type folders go away
    assert (sandbox / "Images").exists()  # it still holds the file that was there before


def test_move_by_pattern(sandbox):
    finder = FinderAdapter()
    args = MoveArgs(folder=str(sandbox), match="*.pdf", destination=str(sandbox / "PDFs"))
    assert finder.affected_count("finder.move", args) == 1
    finder.execute("finder.move", args)
    assert (sandbox / "PDFs" / "a.pdf").exists()


def test_categories():
    from pathlib import Path

    assert files.category(Path("x.HEIC")) == "Images"
    assert files.category(Path("x.dmg")) == "Installers"
    assert files.category(Path("x")) == "Other"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("today", THU), ("tomorrow", date(2026, 12, 18)), ("friday", date(2026, 12, 18)),
        ("thursday", date(2026, 12, 24)), ("next monday", date(2026, 12, 21)),
        ("2027-01-05", date(2027, 1, 5)),
    ],
)  # fmt: skip
def test_parse_day(text, expected):
    assert parse_day(text, THU) == expected


def test_parse_start():
    assert parse_start("tomorrow 3pm", THU) == datetime(2026, 12, 18, 15, 0)
    assert parse_start("friday 09:30", THU) == datetime(2026, 12, 18, 9, 30)
    assert parse_start("2026-12-20T12:00", THU) == datetime(2026, 12, 20, 12, 0)
    assert parse_start("12am", THU) == datetime(2026, 12, 17, 0, 0)
    with pytest.raises(ValueError):
        parse_start("sometime soon", THU)


def test_menu_paths():
    assert split_path("View > Zoom In") == ["View", "Zoom In"]
    assert split_path("File → Export → PDF") == ["File", "Export", "PDF"]
    with pytest.raises(ValueError):
        split_path("Zoom In")


def test_notes_html_escapes():
    assert to_html("a <b>\n\nc") == "<div>a &lt;b&gt;</div><div><br></div><div>c</div>"


def test_terminal_last_lines():
    assert last_lines("1\n2\n3\n\n", 2) == "2\n3"


def test_app_aliases():
    assert real_name("chrome") == "Google Chrome"
    assert real_name("VS Code") == "Visual Studio Code"
    assert real_name("Xcode") == "Xcode"
