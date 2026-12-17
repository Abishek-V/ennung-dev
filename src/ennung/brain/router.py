"""The command model: Qwen3.5-4B through mlx-lm turns a transcript into one validated tool call.

Flow: render the chat template with every adapter's tool schema, generate greedily, parse the
tool call, validate it against the tool's Pydantic model. On failure, retry once with the
error; after that, give up and tell the user. A second, one-token prompt asks the model how
risky the call is (0–4); the classifier only ever uses that to raise a level.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ennung.brain.toolcall import ToolCall, ToolCallError, parse_tool_calls
from ennung.brain.tools import BoundCall, Registry, ToolValidationError

SYSTEM_PROMPT = (
    "You are EnNunG, a voice assistant that controls apps on the user's Mac. "
    "Turn the user's spoken request into exactly one tool call. Use only the tools provided "
    "and fill every required argument. Paths use ~ for the home folder. Dates and times are "
    "local, written as YYYY-MM-DDTHH:MM. Email means Gmail unless the user says Apple Mail or "
    "the Mail app. Use a send tool only when the user says send; otherwise draft. "
    "If no tool fits, call `none` with a short reason. "
    "Now: {now}. {context}"
)

RATING_PROMPT = (
    "Rate how risky this Mac action is, as one digit. 0 look only, 1 create something new, "
    "2 edit or move the user's things, 3 send, share, delete to Trash or run a command, "
    "4 payments, permanent deletion, admin rights, passwords or system settings.\n"
    "Request: {transcript}\nAction: {action}\nAnswer with one digit."
)


@dataclass
class Plan:
    bound: BoundCall | None
    raw: str
    error: str = ""
    retried: bool = False


def system_prompt(context: str = "", now: datetime | None = None) -> str:
    now = now or datetime.now()
    return SYSTEM_PROMPT.format(now=now.strftime("%A %Y-%m-%d %H:%M"), context=context).strip()


def build_prompt(
    tokenizer,
    transcript: str,
    tools: list[dict[str, Any]],
    *,
    context: str = "",
    retry: tuple[str, str] | None = None,
    now: datetime | None = None,
) -> str:
    """Render the chat template. Thinking is off: commands need speed, not essays."""
    messages: list[dict[str, str]] = [
        {"role": "system", "content": system_prompt(context, now)},
        {"role": "user", "content": transcript},
    ]
    if retry is not None:
        bad_output, error = retry
        messages.append({"role": "assistant", "content": bad_output})
        messages.append(
            {
                "role": "user",
                "content": f"That tool call didn't work: {error} Reply with one corrected call.",
            }
        )
    return tokenizer.apply_chat_template(
        messages, tools=tools, add_generation_prompt=True, tokenize=False, enable_thinking=False
    )


def parse_rating(text: str) -> int | None:
    m = re.search(r"[0-4]", text)
    return int(m.group()) if m else None


def validate_output(text: str, registry: Registry) -> BoundCall:
    """Parse and validate the first tool call; raises ToolCallError or ToolValidationError."""
    return registry.validate(parse_tool_calls(text)[0])


class CommandModel:
    def __init__(self, model_id: str, registry: Registry, max_tokens: int = 256) -> None:
        self.model_id = model_id
        self.registry = registry
        self.max_tokens = max_tokens
        self._model = None
        self._tokenizer = None
        self._tools = registry.schemas()

    def load(self) -> None:
        from mlx_lm import load

        try:
            self._model, self._tokenizer = load(self.model_id)
        except Exception as e:
            raise RuntimeError(
                f"Couldn't load the command model '{self.model_id}': {e}. Check the Hugging Face "
                "repo id and set command_model in ~/.ennung/config.yaml."
            ) from e

    def _generate(self, prompt: str, max_tokens: int) -> str:
        if self._model is None:
            self.load()
        from mlx_lm import generate

        return generate(self._model, self._tokenizer, prompt=prompt, max_tokens=max_tokens)

    def raw(self, transcript: str, context: str = "", retry: tuple[str, str] | None = None) -> str:
        if self._tokenizer is None:
            self.load()
        prompt = build_prompt(
            self._tokenizer, transcript, self._tools, context=context, retry=retry
        )
        return self._generate(prompt, self.max_tokens)

    def plan(self, transcript: str, context: str = "") -> Plan:
        text = self.raw(transcript, context)
        try:
            return Plan(validate_output(text, self.registry), text)
        except (ToolCallError, ToolValidationError) as first:
            text2 = self.raw(transcript, context, retry=(text, str(first)))
            try:
                return Plan(validate_output(text2, self.registry), text2, retried=True)
            except (ToolCallError, ToolValidationError) as second:
                return Plan(None, text2, error=str(second), retried=True)

    def rate(self, transcript: str, call: ToolCall | BoundCall) -> int | None:
        """The model's one-digit risk rating, or None if it doesn't answer with a digit."""
        if self._tokenizer is None:
            self.load()
        content = RATING_PROMPT.format(transcript=transcript, action=call.pretty())
        prompt = self._tokenizer.apply_chat_template(
            [{"role": "user", "content": content}],
            add_generation_prompt=True,
            tokenize=False,
            enable_thinking=False,
        )
        return parse_rating(self._generate(prompt, max_tokens=2))
