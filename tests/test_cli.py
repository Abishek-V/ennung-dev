import pytest

from ennung import config
from ennung.__main__ import main


@pytest.fixture(autouse=True)
def temp_home(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "HOME", tmp_path)
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "config.yaml")


def test_run_prints_mode(capsys):
    assert main(["run"]) == 0
    assert "mode: balanced" in capsys.readouterr().out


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
