"""User settings, kept in ~/.ennung/config.yaml.

Model paths, the hotkey and
the mode live here so nothing else hard-codes them.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml

from ennung.safety.levels import DEFAULT_MODE, Mode

HOME = Path.home() / ".ennung"
CONFIG_FILE = HOME / "config.yaml"
LOG_DIR = HOME / "logs"  # audit log and latency log; never leaves the Mac


@dataclass
class Config:
    mode: str = DEFAULT_MODE.value
    hotkey: str = "right_option"  # hold to talk
    wake_word: bool = False  # off by default; push-to-talk is the main way in
    offline: bool = False  # --offline blocks all network access after models download
    stt_model: str = "mlx-community/parakeet-tdt-0.6b-v3"  # check exact repo id on day 1
    command_model: str = "mlx-community/Qwen3.5-4B-4bit"  # check exact repo id on day 1
    planner_model: str = "mlx-community/Qwen3.5-9B-4bit"  # loaded only for 3+ step plans
    approval_timeout_s: int = 30  # no answer counts as reject
    model_rating: bool = True  # let the command model raise (never lower) a danger level
    max_steps_per_command: int = 10
    extra: dict = field(default_factory=dict)

    @property
    def mode_enum(self) -> Mode:
        return Mode(self.mode)


def load() -> Config:
    if not CONFIG_FILE.exists():
        return Config()
    data = yaml.safe_load(CONFIG_FILE.read_text()) or {}
    known = {k: v for k, v in data.items() if k in Config.__dataclass_fields__}
    return Config(**known)


def save(cfg: Config) -> None:
    HOME.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(yaml.safe_dump(asdict(cfg), sort_keys=False))
