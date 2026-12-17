import json

import numpy as np

from ennung.audio.hotkey import Action
from ennung.audio.recorder import SAMPLE_RATE
from ennung.engine import Outcome
from ennung.latency import CommandTimer
from ennung.listen import Listener


def speech(seconds=1.0):
    t = np.arange(int(SAMPLE_RATE * seconds)) / SAMPLE_RATE
    return (0.3 * np.sin(2 * np.pi * 300 * t)).astype(np.float32)


class FakeMic:
    def __init__(self, audio):
        self.audio, self.started, self.stopped = audio, 0, 0

    def start(self):
        self.started += 1

    def stop(self):
        self.stopped += 1
        return self.audio


class FakeSTT:
    def __init__(self, text):
        self.text, self.calls = text, 0

    def transcribe(self, audio):
        self.calls += 1
        return self.text


class FakeBound:
    tool = "app.open"


class FakeEngine:
    def __init__(self):
        self.seen = []

    def handle(self, transcript, timer):
        self.seen.append(transcript)
        timer.mark("plan")
        timer.mark("action")
        return Outcome(transcript, path="fast", bound=FakeBound(), decision="run")


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        self.t += 0.1
        return self.t


def make(tmp_path, audio, text):
    out = []
    listener = Listener(
        FakeMic(audio), FakeSTT(text), FakeEngine(), tmp_path / "latency.jsonl",
        out=out.append, clock=Clock(),
    )  # fmt: skip
    return listener, out


def test_process_hands_the_transcript_to_the_engine_and_logs(tmp_path):
    listener, out = make(tmp_path, speech(), "open notes")
    timer = CommandTimer(clock=listener.clock)
    timer.mark("release")
    record = listener.process(speech(), timer)
    assert 'heard: "open notes"' in out
    assert listener.engine.seen == ["open notes"]
    assert record["tool"] == "app.open" and record["path"] == "fast"
    assert out[-1].startswith("timings: transcript")
    logged = json.loads((tmp_path / "latency.jsonl").read_text())
    assert set(logged["ms"]) == {"transcript", "plan", "action"}


def test_silence_skips_models(tmp_path):
    silent = np.zeros(SAMPLE_RATE, dtype=np.float32)
    listener, out = make(tmp_path, silent, "x")
    timer = CommandTimer(clock=listener.clock)
    timer.mark("release")
    record = listener.process(silent, timer)
    assert listener.stt.calls == 0 and listener.engine.seen == []
    assert "heard nothing" in out
    assert "tool" not in record


def test_press_release_runs_one_command_on_the_worker(tmp_path):
    listener, out = make(tmp_path, speech(), "open notes")
    listener.on_action(Action.PRESS)
    listener.on_action(Action.RELEASE)
    listener.worker.shutdown(wait=True)
    assert listener.mic.started == 1 and listener.mic.stopped == 1
    assert listener.engine.seen == ["open notes"]
    assert not listener._busy.locked()


def test_chord_cancels_without_running(tmp_path):
    listener, out = make(tmp_path, speech(), "x")
    listener.on_action(Action.PRESS)
    listener.on_action(Action.CHORD)
    listener.on_action(Action.RELEASE)
    listener.worker.shutdown(wait=True)
    assert listener.stt.calls == 0
    assert listener.mic.stopped == 1


def test_release_without_press_is_ignored(tmp_path):
    listener, out = make(tmp_path, speech(), "x")
    listener.on_action(Action.RELEASE)
    assert listener.mic.stopped == 0
