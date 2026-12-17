import numpy as np

from ennung.audio.recorder import SAMPLE_RATE, trim_silence


def tone(seconds, amp=0.5):
    t = np.arange(int(SAMPLE_RATE * seconds)) / SAMPLE_RATE
    return (amp * np.sin(2 * np.pi * 440 * t)).astype(np.float32)


def test_trims_silence_around_speech():
    audio = np.concatenate([np.zeros(SAMPLE_RATE), tone(0.5), np.zeros(SAMPLE_RATE)])
    out = trim_silence(audio)
    # 0.5 s of tone plus up to 100 ms of padding each side, rounded to 30 ms frames.
    assert 0.5 * SAMPLE_RATE <= len(out) <= 0.8 * SAMPLE_RATE


def test_all_silence_gives_empty():
    assert len(trim_silence(np.zeros(SAMPLE_RATE, dtype=np.float32))) == 0


def test_empty_input():
    assert len(trim_silence(np.zeros(0, dtype=np.float32))) == 0
