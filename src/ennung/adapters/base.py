"""What every app adapter looks like.

An adapter names its app, offers a short list of typed tools, runs them, and can say in a few
lines what is in front of the user. Adapters never decide whether an action is allowed: the
safety gate does, before `execute()` is called. Pure Python; macOS calls live in subclasses.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, ClassVar

from pydantic import BaseModel

from ennung.safety.levels import Severity


class NoArgs(BaseModel):
    pass


@dataclass(frozen=True)
class ToolSpec:
    name: str  # "finder.open"; the part after the dot picks the `do_<name>` method
    description: str
    args: type[BaseModel] = NoArgs
    severity: Severity = Severity.LOOK  # the tool's default; the classifier can only raise it
    kind: str = ""  # "terminal", "send", "delete", "move" or "menu": switches on argument rules
    reads_untrusted: bool = False  # returns text other people wrote (notes, terminal output)

    @property
    def method(self) -> str:
        return "do_" + self.name.split(".")[-1]


@dataclass
class Result:
    ok: bool
    message: str
    data: Any = None
    untrusted: bool = False  # data came from emails, pages, notes or files (safety rule 6)


@dataclass
class Adapter:
    """Base class. Subclasses set `name`, `bundle_id`, `tools` and write `do_<tool>` methods."""

    name: ClassVar[str] = ""
    bundle_id: ClassVar[str] = ""
    tools: ClassVar[list[ToolSpec]] = []
    options: dict = field(default_factory=dict)

    def spec(self, tool: str) -> ToolSpec:
        for t in self.tools:
            if t.name == tool:
                return t
        raise KeyError(tool)

    def execute(self, tool: str, args: BaseModel, dry_run: bool = False) -> Result:
        method = getattr(self, self.spec(tool).method)
        return method(args, dry_run=dry_run)

    def preview(self, tool: str, args: BaseModel) -> str:
        """What the action would do, shown before approval. Defaults to the dry run."""
        try:
            return self.execute(tool, args, dry_run=True).message
        except Exception as e:  # a preview must never stop the approval prompt
            return f"(no preview: {e})"

    def affected_count(self, tool: str, args: BaseModel) -> int | None:
        """How many files or recipients an action touches, for the >20 files rule."""
        return None

    def state(self) -> str:
        """A few lines on what is in front: window, selection, URL. Empty if unknown."""
        return ""
