# EnNunG

**Control your Mac by voice. Fully offline. Free and open source.**

EnNunG - Your Mac’s new favourite colleague — takes voice commands, gets things done.
Start the convo with our own Kongu Tamil's respectful "Hey".

<!-- Day 7: demo GIF goes here. Recorded with Wi-Fi off. -->

EnNunG listens while you hold a key (or, if you turn it on, for a wake word), works out what
you asked, checks how risky it is, and then drives your Mac apps through accessibility,
AppleScript and keyboard shortcuts. Speech recognition, the language model and the voice all
run on your Mac. Nothing leaves it.

> **Status: pre-alpha, being built in public.** v0.1.0 is planned for the end of week one.
> Days 1 to 4 are in: push-to-talk, local speech and command models, the safety gate with
> typed approvals, and adapters for Finder, Notes, Calendar, Terminal, Chrome (with Gmail and
> Google Docs), Apple Mail, VS Code, Claude Code and any app's menu bar.
> Setup, checks and Mac notes: [docs/setup.md](docs/setup.md).

## Why EnNunG

|                | Cloud screen agents             | EnNunG                               |
| -------------- | ------------------------------- | ------------------------------------ |
| Where it runs  | A cloud service watching a live screen feed | Your Mac only, nothing leaves it |
| Offline        | No                              | Yes, works with Wi-Fi off            |
| Cost           | Paid subscription               | Free, open-source core               |
| Usage cap      | Weekly hour limits              | None                                 |
| How it acts    | Reads pixels and clicks         | Scripts, links, shortcuts and the accessibility tree: exact and repeatable |

<!-- Day 7: swap in the named comparison table from the build plan, with sources and the date checked. -->

## Install

Requires an Apple silicon Mac and macOS. Python 3.12 is installed for you by uv.

```bash
git clone https://github.com/Abishek-V/ennung-dev.git
cd ennung-dev
uv sync                 # hotkey, mic, speech to text, command model, app adapters
uv run ennung doctor    # checks permissions, models and app settings
uv run ennung run       # hold Right Option and speak
```

`ennung run` prints what it heard, the tool call, its danger level and whether it runs or
waits; approvals are typed in the terminal until the panel arrives. Without the mic:
`uv run ennung plan "tidy up my downloads"` shows what would happen, and `ennung do` runs it.
`uv run ennung sandbox --apps` makes throwaway test files, and `ennung undo` reverses the last
file move.

Or install just the command: `uv tool install git+https://github.com/Abishek-V/ennung-dev`.

Optional extras: `uv sync --extra control` (accessibility tree),
`--extra ui` (menu bar, talk-back voice), `--extra wake` (wake word), or `--all-extras`.

Add `--offline` to `ennung run` to load the models from the local cache only, once they are downloaded.

EnNunG runs from your terminal, so macOS asks you to give Terminal (or iTerm) the Microphone,
Accessibility and Input Monitoring permissions on first launch. `ennung doctor` walks you
through each one. A Homebrew install is planned; there is no downloadable .app.

## Safety modes

Every action is rated from 0 (look) to 4 (critical) before it runs. The mode decides what runs
on its own and what waits for the approval panel. **Sends, deletes, payments and terminal
commands that change anything always wait, in every mode.**

| Mode               | Runs on its own   | Waits for you                          | For                         |
| ------------------ | ----------------- | -------------------------------------- | --------------------------- |
| Easy               | Levels 0 to 2     | Level 3; level 4 needs a click or key hold | Everyday browsing and notes |
| Balanced (default) | Levels 0 and 1    | Levels 2 to 4                          | Normal work                 |
| Deep work          | Level 0 only      | Every edit, creation or change         | Coding, writing, client files |
| Present            | Level 0 only      | Everything else is blocked             | Screen sharing and demos    |

In Easy mode only, read-only terminal commands such as `ls` and `git status` run without
asking, as long as they have no pipes, redirects or chaining. Every other terminal command
waits.

Switch modes by voice, from the menu bar, or with `ennung mode deep`.

Built-in guardrails: press Esc twice to cancel everything queued; EnNunG never types into
password fields; deletes go to the Trash, never `rm`; bulk file moves show a dry run first and
write an undo file; Claude Code's own permission prompts are read aloud, never answered.

## Supported apps

v0.1 (week one): Finder, Chrome (with Gmail and Google Docs), Notes, Calendar, Terminal,
VS Code, Apple Mail, Claude Code in Terminal.
Week two: Slack, Microsoft Teams, Outlook, Firefox, DuckDuckGo.
Any app: a generic adapter reads the front app's menu bar, so EnNunG can use apps it has never
seen.

## How it works

One Python process: **hear → understand → check → act.** Common commands skip the language
model through rule-based shortcuts. Everything else goes to a small local model that picks a
typed tool call, which is validated before it can run. Every action crosses the same safety
gate.

| Job              | Model                         |
| ---------------- | ----------------------------- |
| Speech to text   | Parakeet TDT 0.6B v3 (MLX)    |
| Commands         | Qwen3.5-4B, 4-bit (MLX)       |
| Multi-step plans | Qwen3.5-9B, 4-bit, loaded only when needed |
| Voice            | Kokoro-82M (MLX), macOS `say` fallback |

<!-- Day 7: architecture image and the local-model benchmark table. -->

## Contributing

Each app is a small adapter. A guide to adding an app (in Python, or later in YAML with no
code) arrives with v0.1. Issues tagged **good first issue** each cover one missing app.

## Licence

Apache License 2.0. See [LICENSE](LICENSE).
