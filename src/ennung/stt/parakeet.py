"""Speech to text with Parakeet TDT 0.6B v3 through parakeet-mlx.

The model loads once and stays in memory. Audio comes in as float32, mono, 16 kHz from the
recorder and goes straight to the model, never through a file.
"""

from __future__ import annotations

import numpy as np

# Parakeet needs a little audio to produce anything; shorter clips are treated as no speech.
MIN_SECONDS = 0.3


class ParakeetSTT:
    def __init__(self, model_id: str) -> None:
        self.model_id = model_id
        self._model = None

    def load(self) -> None:
        from parakeet_mlx import from_pretrained

        try:
            self._model = from_pretrained(self.model_id)
        except Exception as e:
            raise RuntimeError(
                f"Couldn't load the speech model '{self.model_id}': {e}. Check the Hugging Face "
                "repo id and set stt_model in ~/.ennung/config.yaml."
            ) from e

    def transcribe(self, audio: np.ndarray) -> str:
        if self._model is None:
            self.load()
        import mlx.core as mx
        from parakeet_mlx.audio import get_logmel

        sample_rate = self._model.preprocessor_config.sample_rate
        if len(audio) < MIN_SECONDS * sample_rate:
            return ""
        mel = get_logmel(mx.array(audio, dtype=mx.bfloat16), self._model.preprocessor_config)
        return self._model.generate(mel)[0].text.strip()
