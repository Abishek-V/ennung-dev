"""Voice pipeline: hold Right Option, speak, release; EnNunG plans, checks and acts.

hotkey -> mic -> trim -> Parakeet -> engine (fast path or Qwen3.5-4B -> gate -> approval ->
adapter), printed with timings. Models load once at start and stay
in memory. Model loading and every command run on one worker thread, so MLX always sees the
same thread and only one command runs at a time; a press while one is running is ignored.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

import numpy as np

from ennung.audio.hotkey import Action
from ennung.audio.recorder import SAMPLE_RATE, trim_silence
from ennung.latency import CommandTimer, append_log


class STT(Protocol):
    def transcribe(self, audio: np.ndarray) -> str: ...


class Handler(Protocol):
    def handle(self, transcript: str, timer: CommandTimer): ...


class Mic(Protocol):
    def start(self) -> None: ...
    def stop(self) -> np.ndarray: ...


class Listener:
    def __init__(
        self,
        mic: Mic,
        stt: STT,
        engine: Handler,
        log_file: Path,
        out: Callable[[str], None] = print,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self.mic = mic
        self.stt = stt
        self.engine = engine
        self.log_file = log_file
        self.out = out
        self.clock = clock
        self._listening = False
        self._busy = threading.Lock()
        # One worker: MLX state stays on one thread, and commands never overlap.
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ennung")

    def on_action(self, action: Action) -> None:
        """Called from the hotkey tap on the main thread. Must return quickly."""
        if action is Action.PRESS:
            if self._busy.locked():
                self.out("(still working on the last command)")
                return
            self.mic.start()
            self._listening = True
            self.out("listening...")
        elif action is Action.RELEASE and self._listening:
            self._listening = False
            timer = CommandTimer(clock=self.clock)
            timer.mark("release")
            audio = self.mic.stop()
            self._busy.acquire()
            self.worker.submit(self._run, audio, timer)
        elif action is Action.CHORD and self._listening:
            # Right Option was used as a modifier for typing, not held to talk.
            self._listening = False
            self.mic.stop()

    def _run(self, audio: np.ndarray, timer: CommandTimer) -> None:
        try:
            self.process(audio, timer)
        except Exception as e:  # keep listening after a bad command
            self.out(f"error: {e}")
        finally:
            self._busy.release()

    def process(self, audio: np.ndarray, timer: CommandTimer) -> dict:
        """Transcribe and plan one command, print the result, append the latency log."""
        seconds = round(len(audio) / SAMPLE_RATE, 2)
        speech = trim_silence(audio)
        transcript = self.stt.transcribe(speech) if len(speech) else ""
        timer.mark("transcript")
        record: dict = {
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
            "audio_s": seconds,
            "transcript": transcript,
        }
        if not transcript:
            self.out("heard nothing")
        else:
            self.out(f'heard: "{transcript}"')
            outcome = self.engine.handle(transcript, timer)
            record["tool"] = outcome.bound.tool if outcome.bound else None
            record["path"] = outcome.path
            record["decision"] = outcome.decision
        record["ms"] = timer.durations_ms()
        record["total_ms"] = timer.total_ms()
        self.out(f"timings: {timer.summary()}")
        append_log(self.log_file, record)
        return record
