"""The command model: Qwen3.5-4B through mlx-lm turns a transcript into a tool call.

Day 1 scope: load the model once, offer a small starter tool list, print the tool call.
Nothing is executed. Day 2 replaces STARTER_TOOLS with each adapter's real Pydantic schemas,
adds the fast-path rules in front, and validation with one retry behind.
"""

from __future__ import annotations

from typing import Any

from ennung.brain.toolcall import ToolCall, parse_tool_calls

SYSTEM_PROMPT = (
    "You are EnNunG, a voice assistant that controls apps on the user's Mac. "
    "Turn the user's spoken request into exactly one tool call. "
    "Use only the tools provided. Paths use ~ for the home folder. "
    "If no tool fits, call `none` with a short reason."
)


def _tool(name: str, description: str, **params: str) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {k: {"type": "string", "description": v} for k, v in params.items()},
                "required": list(params),
            },
        },
    }


# Enough to see the model pick tools and fill arguments on day 1. Names match evals/commands.yaml.
STARTER_TOOLS: list[dict[str, Any]] = [
    _tool("app.open", "Open or switch to a Mac app.", app="App name, e.g. Notes"),
    _tool("finder.open", "Open a folder in Finder.", path="Folder path, e.g. ~/Downloads"),
    _tool(
        "finder.trash",
        "Move matching files in a folder to the Trash.",
        folder="Folder path",
        match="Filename pattern, e.g. Screenshot*",
    ),
    _tool("notes.create", "Create a new note in Apple Notes.", title="Note title"),
    _tool("chrome.open_url", "Open a web page in Chrome.", url="Full URL"),
    _tool("terminal.run", "Run a shell command in Terminal.", command="The exact command"),
    _tool("none", "No tool fits the request.", reason="Why nothing fits"),
]


def build_prompt(tokenizer, transcript: str, tools: list[dict[str, Any]] | None = None) -> str:
    """Render the chat template with tools. Thinking is off: commands need speed, not essays."""
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": transcript},
    ]
    return tokenizer.apply_chat_template(
        messages,
        tools=tools if tools is not None else STARTER_TOOLS,
        add_generation_prompt=True,
        tokenize=False,
        enable_thinking=False,
    )


class CommandModel:
    def __init__(self, model_id: str, max_tokens: int = 256) -> None:
        self.model_id = model_id
        self.max_tokens = max_tokens
        self._model = None
        self._tokenizer = None

    def load(self) -> None:
        from mlx_lm import load

        try:
            self._model, self._tokenizer = load(self.model_id)
        except Exception as e:
            raise RuntimeError(
                f"Couldn't load the command model '{self.model_id}': {e}. Check the Hugging Face "
                "repo id and set command_model in ~/.ennung/config.yaml."
            ) from e

    def raw(self, transcript: str) -> str:
        """The model's raw text for a transcript (greedy decoding, so runs repeat)."""
        if self._model is None:
            self.load()
        from mlx_lm import generate

        prompt = build_prompt(self._tokenizer, transcript)
        return generate(self._model, self._tokenizer, prompt=prompt, max_tokens=self.max_tokens)

    def plan(self, transcript: str) -> tuple[ToolCall | None, str]:
        """Return (first tool call or None, raw model text)."""
        text = self.raw(transcript)
        try:
            return parse_tool_calls(text)[0], text
        except ValueError:
            return None, text
