import json

import numpy as np

from ennung.audio.hotkey import Action
from ennung.audio.recorder import SAMPLE_RATE
from ennung.brain.toolcall import ToolCall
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


class FakeBrain:
    def __init__(self, call):
        self.call = call

    def plan(self, transcript):
        return self.call, "raw output"


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        self.t += 0.1
        return self.t


def make(tmp_path, audio, text, call):
    out = []
    listener = Listener(
        FakeMic(audio),
        FakeSTT(text),
        FakeBrain(call),
        tmp_path / "latency.jsonl",
        out=out.append,
        clock=Clock(),
    )
    return listener, out


def test_process_prints_transcript_call_and_timings(tmp_path):
    call = ToolCall(tool="finder.open", args={"path": "~/Downloads"})
    listener, out = make(tmp_path, speech(), "open my downloads folder", call)
    timer = CommandTimer(clock=listener.clock)
    timer.mark("release")
    record = listener.process(speech(), timer)
    assert 'heard: "open my downloads folder"' in out
    assert any("finder.open(path='~/Downloads')" in line for line in out)
    assert out[-1].startswith("timings: transcript")
    assert record["tool_call"] == {"tool": "finder.open", "args": {"path": "~/Downloads"}}
    logged = json.loads((tmp_path / "latency.jsonl").read_text())
    assert set(logged["ms"]) == {"transcript", "plan"}


def test_silence_skips_models(tmp_path):
    listener, out = make(tmp_path, np.zeros(SAMPLE_RATE, dtype=np.float32), "x", None)
    timer = CommandTimer(clock=listener.clock)
    timer.mark("release")
    record = listener.process(np.zeros(SAMPLE_RATE, dtype=np.float32), timer)
    assert listener.stt.calls == 0
    assert "heard nothing" in out
    assert "tool_call" not in record


def test_no_tool_call_shows_model_text(tmp_path):
    listener, out = make(tmp_path, speech(), "sing me a song", None)
    timer = CommandTimer(clock=listener.clock)
    timer.mark("release")
    listener.process(speech(), timer)
    assert any(line.startswith("no tool call; model said: raw output") for line in out)


def test_press_release_runs_one_command_on_the_worker(tmp_path):
    call = ToolCall(tool="app.open", args={"app": "Notes"})
    listener, out = make(tmp_path, speech(), "open notes", call)
    listener.on_action(Action.PRESS)
    listener.on_action(Action.RELEASE)
    listener.worker.shutdown(wait=True)
    assert listener.mic.started == 1 and listener.mic.stopped == 1
    assert any("app.open(app='Notes')" in line for line in out)
    assert not listener._busy.locked()


def test_chord_cancels_without_running(tmp_path):
    listener, out = make(tmp_path, speech(), "x", None)
    listener.on_action(Action.PRESS)
    listener.on_action(Action.CHORD)
    listener.on_action(Action.RELEASE)
    listener.worker.shutdown(wait=True)
    assert listener.stt.calls == 0
    assert listener.mic.stopped == 1


def test_release_without_press_is_ignored(tmp_path):
    listener, out = make(tmp_path, speech(), "x", None)
    listener.on_action(Action.RELEASE)
    assert listener.mic.stopped == 0
