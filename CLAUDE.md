# CLAUDE.md

Context for Claude Code sessions on EnNunG. Read this first; don't re-explore the repo to
rediscover it.

## Goal

EnNunG is an open-source, fully local, English-only voice tool that controls macOS desktop
apps. Push-to-talk (hold Right Option) or an optional wake word. Nothing leaves the Mac; it
must work with Wi-Fi off. Target machine: MacBook Air M5, 24 GB. The name is Kongu Tamil's
respectful "Hey", so every conversation starts with it. Repo: github.com/Abishek-V/ennung-dev.

v0.1.0 ships at the end of week one: push-to-talk, 8 apps (Finder, Chrome with Gmail and
Docs, Notes, Calendar, Terminal, VS Code, Apple Mail, Claude Code in Terminal), all four
safety modes, the approval panel, and a public eval. If the week runs short, ship the cut-down
MVP (drop wake word, talk-back, 9B planner, Mail, Claude Code and the menu bar).

## Decisions

- Licence: Apache 2.0. A future paid tier is a separate package that plugs in through entry
  points; the open core never imports it.
- About 6 focused hours a day; under 5 means the cut-down MVP.
- No paid Apple Developer account. EnNunG ships as a command-line tool, never a notarized
  .app: `uv tool install git+https://github.com/Abishek-V/ennung-dev` now, a Homebrew tap in
  week 2. macOS permissions go to the terminal app that runs it. Don't add signing,
  notarization or .app packaging work without asking.

## Stack

- Python 3.12 exactly (kokoro-mlx needs <3.13). Managed with uv. `src/` layout, hatchling.
- Speech to text: Parakeet TDT 0.6B v3 via parakeet-mlx. Fallback: mlx-whisper.
- Commands: Qwen3.5-4B 4-bit via mlx-lm. Multi-step (3+ steps): Qwen3.5-9B, loaded on demand.
  Exact Hugging Face repo ids are unverified; confirm them on day 1 and update `config.py`.
- Voice: Kokoro-82M via kokoro-mlx (pulls torch and spaCy through misaki[en]; measure the
  install). Fallback: macOS `say`.
- Wake word: openWakeWord, off by default. Its pre-trained models are CC BY-NC-SA: never ship
  them in a paid tier; train a custom "EnNunG" model in week 2 (the name already means a
  respectful "Hey" in Kongu Tamil, so the wake word is the name alone).
- End of speech: Silero VAD as an ONNX file through onnxruntime. Don't add the `silero-vad`
  package: it depends on torch.
- macOS control: osascript (AppleScript and JXA), PyObjC (Quartz key events, EventKit),
  pyax for the accessibility tree. Never atomacos (GPLv2, unmaintained).
- UI: rumps for the menu bar; PyObjC NSPanel for the approval panel and listening overlay.
  No Swift in v1.
- Validation: Pydantic models for every tool call.

## Architecture

One process, one pipeline: **hear → understand → check → act.**

```
hotkey/wake word → mic → VAD → stt (Parakeet)
  → brain: fast-path rules ─┐
  → brain: router (4B) ─────┼→ validated ToolCall → safety gate → adapter.execute()
  → brain: planner (9B) ────┘                        │
                                                  approval panel (if needed), audit log
```

- `src/ennung/audio/` mic, push-to-talk, VAD, wake word
- `src/ennung/stt/` Parakeet, Whisper fallback
- `src/ennung/brain/` fast-path rules, router, planner, tool schemas
- `src/ennung/safety/` severity levels, modes, gate, terminal rules, approvals, audit log
- `src/ennung/control/` osascript, accessibility, key events, URLs
- `src/ennung/adapters/` one class per app: `base`, `core` (open app, none), `finder` (+ `files`
  for tidy plans and undo), `notes`, `calendar` (EventKit), `terminal`, `menu` (generic menu
  bar), `chrome`, `google` (Gmail, Docs), `mail`, `vscode`, `claude_code`; `yaml/` for no-code
  adapters later
- `src/ennung/control/keys.py` shortcuts and typing through System Events
- `src/ennung/fixtures/` files `ennung sandbox` copies in (fake Gmail page, hello.py)
- `src/ennung/ui/` menu bar, approval panel, listening overlay
- `src/ennung/tts/` Kokoro, `say` fallback
- `src/ennung/config.py` settings in `~/.ennung/config.yaml`
- `src/ennung/listen.py` push-to-talk loop; `src/ennung/engine.py` one command start to finish
  (fast path or model → validate → gate → approve → act → audit); `src/ennung/latency.py`
  per-stage timings, appended to `~/.ennung/logs/latency.jsonl`
- `src/ennung/evals.py` scores `evals/intent.yaml` and `evals/danger.yaml`
- `docs/setup.md` setup, checks and Mac compatibility for days 1 to 4
- `evals/` eval sets and fixtures; `tests/` unit tests; `docs/`; `scripts/`

Models stay loaded between commands. Built-in adapters load from `brain/tools.py`; other
packages add adapters through the `ennung.adapters` entry
point group, so a future paid package can add adapters without changing the core.

**Adapter shape:** bundle ID; a list of tools (name, Pydantic args, default severity);
`execute()`; `state()` returning a few lines on what is in front (window, selection, URL).
Ways in, most reliable first: scripting → links and CLIs → keyboard shortcuts →
accessibility tree → (phase 2) screen reading with Qwen3.5-9B vision.

## Safety modes (the rules that must never regress)

Severity: 0 Look, 1 Create, 2 Edit, 3 Outward or destructive (sends, invites, Trash, any
terminal command), 4 Critical (payments, `rm -rf`, `sudo`, `curl … | sh`, `git push --force`,
emptying Trash, system settings, anything near passwords).

| Mode | Runs on its own | Waits |
| --- | --- | --- |
| Easy | 0–2 | 3; 4 needs click or key hold |
| Balanced (default) | 0–1 | 2–4 |
| Deep work | 0 | 1–4 |
| Present | 0 | everything else is **blocked**, not asked |

The code of record is `src/ennung/safety/levels.py` (`decide()`), tested in
`tests/test_safety.py`. Rules:

1. Every action goes through `decide()`, whichever path planned it. No adapter acts on its own.
2. Severity is the **highest** of: the tool's default, argument rules (shlex-parsed terminal
   patterns; >20 files or >1 recipient goes up a level), and the model's one-token rating.
   The model can only raise a level. Unknown or unparseable means level 3.
3. Sends, deletes, payments and terminal commands always wait, in every mode.
   **Exception (decided):** in Easy mode only, a terminal command that passes
   `is_read_only_command()` (allowlist, no pipes, redirects or substitution) runs without
   asking. Controlled by `EASY_RUNS_READ_ONLY_TERMINAL`. Never widen the allowlist without
   tests for the new entry and its dangerous variants.
4. Level 4 is approved only by a click or a one-second key hold, never by voice.
5. No answer in 30 seconds is a reject. Esc twice, or holding push-to-talk 2 s, cancels all.
6. Text read from emails, pages or files goes to the model in a separate data field, never as
   instructions, and any action planned right after reading it goes up one level.
7. Never type into or read `AXSecureTextField`. Deletes go to Trash, never `rm`. Bulk moves
   show a dry run and write an undo file. Max 10 steps per command, 1 plan at a time.
8. Claude Code's permission prompts are read aloud, never answered by EnNunG.
9. Never request Full Disk Access. Mic is live only while the hotkey is held (or in wake-word
   mode, in-memory only). Nothing is recorded to disk unless eval recording is on.
10. Every request, plan, level and decision goes to the local audit log in `~/.ennung/logs`.

## Conventions

- Type hints everywhere; `from __future__ import annotations`. Ruff for lint and format
  (line length 100). Keep `safety/` and `brain/` rules pure Python with no macOS imports, so
  they test on any machine.
- macOS-only imports (PyObjC, mlx, sounddevice) go inside the modules that need them, never in
  `safety/` or package `__init__` files.
- Every tool call from a model is validated against its Pydantic schema; on failure retry once
  with the error, then ask the user. If MLX tool calls stay flaky, switch to llama.cpp with a
  JSON grammar.
- New adapter = new class + entry point + intent eval entries + a severity test for each tool.
- Log per-stage latency for every command: release → transcript → plan → action done.
- Evals never send for real: send tools run in dry-run and assert the draft. Fixtures live in
  `~/EnNunG-Sandbox` and a notes folder and calendar named "EnNunG Test".
- Commit messages: imperative, short subject. One goal per Claude Code session.

## Run and test

```bash
uv sync                    # add --all-extras for control, ui and wake word
uv run ennung doctor       # environment, permissions, models
uv run ennung run          # start listening (add --offline to load models from cache only)
uv run ennung plan "..."   # typed text to the command model, no mic
uv run ennung mode deep    # switch mode: easy | balanced | deep | present
uv run ennung eval intent  # eval sets: intent | e2e | danger | injection | all
uv run pytest              # unit tests
uv run ruff check . && uv run ruff format --check .
```

Permissions (granted to whatever launches EnNunG; from Terminal, that's Terminal):
Microphone, Accessibility, Input Monitoring, Automation (per app), Calendars. Screen Recording
only in phase 2.

## Working with Claude Pro usage

- Start each session from that day's row in the build plan and this file, in plan mode, and
  ask for tests with the code.
- Don't probe apps blindly. Abishek will paste the relevant part of `pyax tree` output.
- Keep heavy output out of the chat: model downloads, eval runs and long logs run in his own
  terminal; only failing lines get pasted.

## 7-day plan (summary)

1. uv repo, hotkey, mic, Parakeet, Qwen3.5-4B, latency logger. Done when: speak → transcript
   and a tool call print with timings.
2. Tool schemas, fast path, router with validation and retry, severity classifier, 4 modes,
   terminal-text approvals, audit log. Done when: intent ≥80%, danger 100%.
3. Adapters: Finder (with tidying), Notes, Calendar, Terminal; generic menu-bar adapter.
4. Adapters: Chrome (Gmail, Docs URLs), Apple Mail, VS Code, Claude Code in Terminal.
5. Menu bar, approval panel, listening overlay, Kokoro talk-back, voice approve and cancel.
6. Full eval and fixes, 9B planner, wake word (off by default), `ennung doctor`.
7. README, demo video, architecture image, benchmark table, v0.1.0 tag.
