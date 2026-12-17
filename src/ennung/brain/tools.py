"""The tool registry: every adapter's tools, their JSON schemas for the model, and validation.

Adapters register through the `ennung.adapters` entry point group, so a separate package can
add apps without touching the core. The built-in adapters are always loaded, even before
`uv sync` has refreshed the entry points.
"""

from __future__ import annotations

from dataclasses import dataclass
from importlib.metadata import entry_points
from typing import Any

from pydantic import BaseModel, ValidationError

from ennung.adapters.base import Adapter, ToolSpec
from ennung.brain.toolcall import ToolCall


class ToolValidationError(ValueError):
    """The model named an unknown tool or gave arguments that don't fit its schema."""


@dataclass
class BoundCall:
    """A tool call that passed validation: the adapter, the tool's spec and parsed arguments."""

    adapter: Adapter
    spec: ToolSpec
    args: BaseModel

    @property
    def tool(self) -> str:
        return self.spec.name

    def args_dict(self) -> dict[str, Any]:
        return self.args.model_dump()

    def pretty(self) -> str:
        return ToolCall(tool=self.tool, args=self.args_dict()).pretty()


def _schema(model: type[BaseModel]) -> dict[str, Any]:
    schema = model.model_json_schema()
    schema.pop("title", None)
    for prop in schema.get("properties", {}).values():
        prop.pop("title", None)
    schema.setdefault("properties", {})
    schema["type"] = "object"
    return schema


class Registry:
    def __init__(self, adapters: list[Adapter]) -> None:
        self.adapters = adapters
        self._tools: dict[str, tuple[Adapter, ToolSpec]] = {}
        for adapter in adapters:
            for spec in adapter.tools:
                if spec.name in self._tools:
                    raise ValueError(f"tool {spec.name} is registered twice")
                self._tools[spec.name] = (adapter, spec)

    def names(self) -> list[str]:
        return list(self._tools)

    def get(self, name: str) -> tuple[Adapter, ToolSpec]:
        return self._tools[name]

    def schemas(self) -> list[dict[str, Any]]:
        """Tools in the OpenAI function format that chat templates expect."""
        return [
            {
                "type": "function",
                "function": {
                    "name": spec.name,
                    "description": spec.description,
                    "parameters": _schema(spec.args),
                },
            }
            for _, spec in self._tools.values()
        ]

    def validate(self, call: ToolCall) -> BoundCall:
        if call.tool not in self._tools:
            close = [n for n in self._tools if n.split(".")[0] == call.tool.split(".")[0]]
            hint = f" Tools in that app: {', '.join(close)}." if close else ""
            raise ToolValidationError(f"There is no tool called {call.tool!r}.{hint}")
        adapter, spec = self._tools[call.tool]
        try:
            args = spec.args.model_validate(call.args)
        except ValidationError as e:
            problems = "; ".join(
                f"{'.'.join(str(x) for x in err['loc']) or 'arguments'}: {err['msg']}"
                for err in e.errors()
            )
            raise ToolValidationError(f"Arguments for {call.tool} don't fit: {problems}") from e
        return BoundCall(adapter, spec, args)


def builtin_adapters() -> list[Adapter]:
    from ennung.adapters.calendar import CalendarAdapter
    from ennung.adapters.chrome import ChromeAdapter
    from ennung.adapters.claude_code import ClaudeCodeAdapter
    from ennung.adapters.core import CoreAdapter
    from ennung.adapters.finder import FinderAdapter
    from ennung.adapters.google import DocsAdapter, GmailAdapter
    from ennung.adapters.mail import MailAdapter
    from ennung.adapters.menu import MenuAdapter
    from ennung.adapters.notes import NotesAdapter
    from ennung.adapters.terminal import TerminalAdapter
    from ennung.adapters.vscode import VSCodeAdapter

    return [
        CoreAdapter(),
        FinderAdapter(),
        NotesAdapter(),
        CalendarAdapter(),
        TerminalAdapter(),
        MenuAdapter(),
        ChromeAdapter(),
        GmailAdapter(),
        DocsAdapter(),
        MailAdapter(),
        VSCodeAdapter(),
        ClaudeCodeAdapter(),
    ]


def load_registry() -> Registry:
    adapters = builtin_adapters()
    known = {type(a) for a in adapters}
    for ep in entry_points(group="ennung.adapters"):
        cls = ep.load()
        if cls not in known:
            adapters.append(cls())
            known.add(cls)
    return Registry(adapters)
