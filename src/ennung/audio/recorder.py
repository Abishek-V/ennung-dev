"""Microphone recording into memory, and silence trimming.

Adapted from Pesu's recorder (MIT, same author). Output is always float32, mono, 16 kHz.
Audio stays in memory and is never written to disk (CLAUDE.md, safety rule 9).
"""

from __future__ import annotations

import threading

import numpy as np

SAMPLE_RATE = 16_000


class Recorder:
    """Records from the default input device between start() and stop()."""

    def __init__(self, sample_rate: int = SAMPLE_RATE) -> None:
        self.sample_rate = sample_rate
        self._chunks: list[np.ndarray] = []
        self._lock = threading.Lock()
        self._stream = None

    @property
    def recording(self) -> bool:
        return self._stream is not None

    def start(self) -> None:
        if self._stream is not None:
            raise RuntimeError("already recording")
        import sounddevice as sd  # lazy, so tests never touch audio hardware

        self._chunks = []
        self._stream = sd.InputStream(
            samplerate=self.sample_rate, channels=1, dtype="float32", callback=self._callback
        )
        self._stream.start()

    def stop(self) -> np.ndarray:
        """Stop recording and return the audio as a 1-D float32 array."""
        if self._stream is None:
            raise RuntimeError("not recording")
        stream, self._stream = self._stream, None
        stream.stop()
        stream.close()
        with self._lock:
            chunks, self._chunks = self._chunks, []
        if not chunks:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(chunks).reshape(-1).astype(np.float32, copy=False)

    def _callback(self, indata, frames, time_info, status) -> None:
        with self._lock:
            self._chunks.append(indata[:, 0].copy())


def trim_silence(
    audio: np.ndarray,
    sample_rate: int = SAMPLE_RATE,
    threshold_db: float = -40.0,
    frame_ms: float = 30.0,
    pad_ms: float = 100.0,
) -> np.ndarray:
    """Cut leading and trailing silence using per-frame RMS energy.

    A frame counts as speech when its RMS is above `threshold_db` (dBFS). Keeps `pad_ms`
    either side of the speech. Returns an empty array if nothing is above the threshold.
    Day 6 can swap this for Silero VAD; push-to-talk only needs the edges trimmed.
    """
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    frame = max(1, int(sample_rate * frame_ms / 1000))
    n_frames = len(audio) // frame + (len(audio) % frame > 0)
    if n_frames == 0:
        return audio

    padded = np.zeros(n_frames * frame, dtype=np.float32)
    padded[: len(audio)] = audio
    rms = np.sqrt(np.mean(padded.reshape(n_frames, frame) ** 2, axis=1))
    loud = np.flatnonzero(rms > 10 ** (threshold_db / 20))
    if loud.size == 0:
        return np.zeros(0, dtype=np.float32)

    pad = int(sample_rate * pad_ms / 1000)
    start = max(0, loud[0] * frame - pad)
    end = min(len(audio), (loud[-1] + 1) * frame + pad)
    return audio[start:end]
