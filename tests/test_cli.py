import pytest

from ennung import __main__ as cli
from ennung import config
from ennung.__main__ import main


@pytest.fixture(autouse=True)
def temp_home(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "HOME", tmp_path)
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "config.yaml")


def test_run_prints_mode_and_needs_a_mac(capsys, monkeypatch):
    monkeypatch.setattr(cli, "_on_mac", lambda: False)
    assert main(["run"]) == 1
    out = capsys.readouterr().out
    assert "mode: balanced" in out
    assert "Apple silicon Mac" in out


def test_plan_needs_a_mac(capsys, monkeypatch):
    monkeypatch.setattr(cli, "_on_mac", lambda: False)
    assert main(["plan", "open", "notes"]) == 1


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


def test_apps_lists_none_yet(capsys):
    assert main(["apps"]) == 0
    assert "Adapters:" in capsys.readouterr().out
