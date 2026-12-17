import json

import pytest

from ennung.latency import CommandTimer, append_log


class FakeClock:
    def __init__(self, *times):
        self.times = list(times)

    def __call__(self):
        return self.times.pop(0)


def test_stage_durations_and_total():
    t = CommandTimer(clock=FakeClock(10.0, 10.25, 11.0, 11.05))
    for stage in ("release", "transcript", "plan", "action"):
        t.mark(stage)
    assert t.durations_ms() == {"transcript": 250.0, "plan": 750.0, "action": 50.0}
    assert t.total_ms() == 1050.0
    assert t.summary() == "transcript 250 ms | plan 750 ms | action 50 ms | total 1050 ms"


def test_skipped_stage_measures_from_previous_mark():
    t = CommandTimer(clock=FakeClock(0.0, 0.2, 1.0))
    t.mark("release")
    t.mark("transcript")
    t.mark("action")  # no plan, e.g. a fast-path command later on
    assert t.durations_ms() == {"transcript": 200.0, "action": 800.0}


def test_total_needs_release_and_another_stage():
    t = CommandTimer(clock=FakeClock(0.0))
    assert t.total_ms() is None
    t.mark("release")
    assert t.total_ms() is None
    assert t.summary() == ""


def test_unknown_stage_rejected():
    with pytest.raises(ValueError):
        CommandTimer().mark("thinking")


def test_append_log_writes_json_lines(tmp_path):
    log = tmp_path / "logs" / "latency.jsonl"
    append_log(log, {"transcript": "open notes", "total_ms": 812.4})
    append_log(log, {"transcript": "new tab"})
    lines = [json.loads(line) for line in log.read_text().splitlines()]
    assert [r["transcript"] for r in lines] == ["open notes", "new tab"]
