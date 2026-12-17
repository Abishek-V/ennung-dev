"""Tool calls from the command model: the Pydantic shape and a parser for Qwen's output.

Qwen models write a tool call inside <tool_call> ... </tool_call>, either as JSON
({"name": ..., "arguments": {...}}) or in the Qwen3-Coder XML style
(<function=name><parameter=key>value</parameter></function>). Both are handled here, and
any <think> block is dropped first. Pure Python, so it tests on any machine.
"""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import BaseModel, Field

_THINK = re.compile(r"<think>.*?(</think>|$)", re.DOTALL)
_TOOL_CALL = re.compile(r"<tool_call>(.*?)(?:</tool_call>|$)", re.DOTALL)
_FUNCTION = re.compile(r"<function=([^>\s]+)>(.*?)(?:</function>|$)", re.DOTALL)
_PARAMETER = re.compile(r"<parameter=([^>\s]+)>(.*?)(?:</parameter>|$)", re.DOTALL)


class ToolCall(BaseModel):
    """One action the model wants. Day 2 validates `args` against each tool's own schema."""

    tool: str = Field(min_length=1)
    args: dict[str, Any] = Field(default_factory=dict)

    def pretty(self) -> str:
        args = ", ".join(f"{k}={v!r}" for k, v in self.args.items())
        return f"{self.tool}({args})"


class ToolCallError(ValueError):
    """The model's output held no usable tool call."""


def _from_json(body: str) -> ToolCall:
    data = json.loads(body)
    name = data.get("name") or data.get("tool")
    args = data.get("arguments", data.get("args", {}))
    if isinstance(args, str):  # some templates double-encode the arguments
        args = json.loads(args)
    return ToolCall(tool=name, args=args or {})


def _coerce(value: str) -> Any:
    value = value.strip()
    try:
        return json.loads(value)
    except ValueError:
        return value


def _from_xml(body: str) -> ToolCall:
    m = _FUNCTION.search(body)
    if m is None:
        raise ToolCallError("no <function=...> in tool call")
    args = {k: _coerce(v) for k, v in _PARAMETER.findall(m.group(2))}
    return ToolCall(tool=m.group(1), args=args)


def parse_tool_calls(text: str) -> list[ToolCall]:
    """Return every tool call in the model's output, in order. Raises ToolCallError if none."""
    text = _THINK.sub("", text)
    bodies = [b.strip() for b in _TOOL_CALL.findall(text)]
    if not bodies:
        stripped = text.strip()
        if stripped.startswith("{"):
            bodies = [stripped]  # a bare JSON object with no tags
        elif "<function=" in stripped:
            bodies = [stripped]
    calls: list[ToolCall] = []
    for body in bodies:
        try:
            calls.append(_from_xml(body) if body.startswith("<function=") else _from_json(body))
        except (ValueError, TypeError, AttributeError) as e:
            raise ToolCallError(f"couldn't read tool call {body[:80]!r}: {e}") from e
    if not calls:
        raise ToolCallError(f"no tool call in model output: {text.strip()[:120]!r}")
    return calls
