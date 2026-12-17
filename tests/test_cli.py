import pytest

from ennung import __main__ as cli
from ennung import config
from ennung.__main__ import main


@pytest.fixture(autouse=True)
def temp_home(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "HOME", tmp_path)
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "config.yaml")
    monkeypatch.setattr(config, "LOG_DIR", tmp_path / "logs")


def test_run_prints_mode_and_needs_a_mac(capsys, monkeypatch):
    monkeypatch.setattr(cli, "_on_mac", lambda: False)
    assert main(["run"]) == 1
    out = capsys.readouterr().out
    assert "mode: balanced" in out
    assert "Apple silicon Mac" in out


def test_plan_off_mac_uses_the_fast_path_and_never_acts(capsys, monkeypatch):
    monkeypatch.setattr(cli, "_on_mac", lambda: False)
    assert main(["plan", "open", "my", "downloads", "folder"]) == 0
    out = capsys.readouterr().out
    assert "fast path" in out
    assert "fast: finder.open(path='~/Downloads') | level 0 | run" in out
    assert "(dry run)" in out


def test_plan_off_mac_without_a_rule_fails(capsys, monkeypatch):
    monkeypatch.setattr(cli, "_on_mac", lambda: False)
    assert main(["plan", "email", "the", "team", "the", "deck"]) == 1
    assert "couldn't plan that" in capsys.readouterr().out


def test_plan_needs_text():
    with pytest.raises(SystemExit):
        main(["plan"])


def test_mode_round_trip(capsys):
    assert main(["mode", "deep"]) == 0
    capsys.readouterr()
    assert main(["mode"]) == 0
    assert capsys.readouterr().out.strip() == "deep"


def test_unknown_mode_rejected():
    with pytest.raises(SystemExit):
        main(["mode", "yolo"])


def test_apps_lists_adapters_and_tools(capsys):
    assert main(["apps"]) == 0
    out = capsys.readouterr().out
    for name in ("finder.tidy", "notes.create", "calendar.add_event", "terminal.run", "menu.click"):
        assert name in out


def test_sandbox_makes_files_once(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "SANDBOX", tmp_path / "sb")
    assert main(["sandbox"]) == 0
    sb = tmp_path / "sb"
    loose = [p for p in sb.iterdir() if p.is_file()]
    assert len(loose) == len(cli.SANDBOX_FILES)
    assert "Send" in (sb / "web" / "fake-gmail.html").read_text()
    assert (sb / "code" / "hello.py").exists()
    assert main(["sandbox", "--bulk"]) == 0
    assert len([p for p in sb.iterdir() if p.is_file()]) == len(loose) + 25


def test_undo_with_nothing_to_undo(tmp_path, monkeypatch, capsys):
    from ennung.adapters import files

    monkeypatch.setattr(files, "UNDO_DIR", tmp_path / "undo")
    assert main(["undo"]) == 0
    assert "Nothing to undo" in capsys.readouterr().out


def test_eval_danger_is_100_percent(capsys):
    assert main(["eval", "danger"]) == 0
    assert "(100%)" in capsys.readouterr().out
