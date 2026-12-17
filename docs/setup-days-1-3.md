# EnNunG: setup, checks and Mac compatibility (days 1 to 3)

One page to get the day 1 to 3 build running on your Mac and to check that it works.
Everything here runs in Terminal from the repo folder. Nothing leaves the Mac.

What days 1 to 3 give you:

- **Day 1:** hold Right Option, speak, release. Parakeet turns speech into text and Qwen3.5-4B
  picks a tool call. Each stage is timed.
- **Day 2:** typed tool schemas, fast-path rules for common commands, a router that validates
  the model's call and retries once, a danger classifier (levels 0 to 4), the four modes,
  approvals typed in the terminal, and an audit log.
- **Day 3:** adapters for Finder (open, list, new folder, rename, move, tidy by type, Trash),
  Notes, Calendar and Terminal, plus a generic menu-bar adapter for any app. Bulk moves show
  a dry run first and can be undone with `ennung undo`.

## 1. Check the Mac first

| Need | How to check | Notes |
| --- | --- | --- |
| Apple silicon (M1 or later) | Apple menu > About This Mac shows "Chip: Apple M…" | MLX does not run on Intel Macs. |
| macOS 14 Sonoma or later | Same window | Calendar uses macOS 14's full-access permission; older versions fall back but are untested. |
| 16 GB memory is comfortable | Same window | 8 GB runs Parakeet plus the 4-bit 4B model; the 9B planner (day 6) will be tight. |
| About 10 GB free disk | Apple menu > System Settings > General > Storage | Models download to `~/.cache/huggingface`. |
| Xcode command line tools | `xcode-select -p` prints a path | If not, `xcode-select --install`. Needed by git. |
| Terminal or iTerm | Whichever you use | Permissions are granted to that app, so stick to one. |

Python 3.12 is installed for you by uv. You don't need Homebrew Python.

## 2. One-time setup

```bash
# 1. Install uv (Python and package manager)
curl -LsSf https://astral.sh/uv/install.sh | sh
exec $SHELL -l            # reload the shell so `uv` is found

# 2. Get the code (the repo is private, so sign in to GitHub first)
gh auth login             # or use an SSH key
git clone https://github.com/Abishek-V/ennung-dev.git
cd ennung-dev

# 3. Install everything for days 1 to 3
uv sync                   # Python 3.12, MLX, Parakeet, mlx-lm, PyObjC (Quartz, EventKit)

# 4. Quick health check
uv run ennung doctor      # macOS, Apple silicon, Python 3.12 (permission checks come on day 6)
uv run pytest -q          # should end with "180 passed"
uv run ennung eval danger # should print "danger: 52/52 (100%)"
```

### Confirm the model ids (first run only)

The Hugging Face ids in `src/ennung/config.py` could not be checked from the build machine:

- speech: `mlx-community/parakeet-tdt-0.6b-v3`
- commands: `mlx-community/Qwen3.5-4B-4bit`

The first `ennung run` or `ennung plan` downloads them. If a download fails with "not found",
look up the right id on huggingface.co and put it in `~/.ennung/config.yaml`:

```yaml
stt_model: mlx-community/<the parakeet repo>
command_model: mlx-community/<the qwen repo>
```

After the first download, `uv run ennung run --offline` (or `offline: true` in the config)
loads models from the cache only, so you can test with Wi-Fi off.

### Grant permissions

macOS asks the first time each one is needed. Grant them to **Terminal** (or iTerm), because
EnNunG runs inside it. All are in System Settings > Privacy & Security.

| Permission | Needed for | When macOS asks |
| --- | --- | --- |
| Microphone | Recording while you hold the key | First `ennung run` |
| Accessibility | Reading the Right Option key; menu-bar adapter | First `ennung run` (add Terminal by hand if no prompt) |
| Input Monitoring | Reading the Right Option key | First `ennung run`; quit and reopen Terminal after granting |
| Automation > Finder | Trash, front-window info | First Trash or tidy command |
| Automation > Notes | All note commands | First note command |
| Automation > Terminal | `terminal.run` and `terminal.read` | First terminal command |
| Automation > System Events | Menu-bar adapter (`menu.list`, `menu.click`) | First menu command |
| Calendars (Full Access) | Listing and adding events | First calendar command |

If a command fails with an error about "not authorised" (-1743) or "assistive access"
(-1719), the matching Automation or Accessibility switch is off. Turn it on and try again.

### Make the test fixtures

Day 3 is tested on throwaway data, never your real folders:

```bash
uv run ennung sandbox --apps   # ~/EnNunG-Sandbox with 14 mixed files,
                               # plus a Notes folder and a calendar named "EnNunG Test"
uv run ennung sandbox --bulk   # adds 25 more files, for the "more than 20 files" rule
```

Running it again never overwrites anything; it only adds missing files.

## 3. Commands you'll use

| Command | What it does |
| --- | --- |
| `uv run ennung run` | Listen: hold Right Option, speak, release. Add `--dry-run` to never act. |
| `uv run ennung plan "…"` | Show what a typed command would do. Never acts, never asks. |
| `uv run ennung do "…"` | Run a typed command for real, with approvals. `--fast-only` skips the model. |
| `uv run ennung undo` | Move back the files from the last move, rename or tidy. |
| `uv run ennung mode [easy\|balanced\|deep\|present]` | Show or set the safety mode. |
| `uv run ennung eval intent\|danger` | Score the eval sets (`--fast-only` for rules only). |
| `uv run ennung apps` | List adapters and their tools. |

Quote typed commands that contain dashes: `uv run ennung plan "in the terminal run ls -la"`.

Approvals in the terminal (until the panel arrives on day 5): press **Enter** to run, **n** to
cancel. Level 4 actions need the word `approve` typed out. No answer in 30 seconds cancels.

## 4. Things to check, day by day

### Day 1: hear and plan

- [ ] `uv run ennung run` prints "Ready" after both models load. Note the load times.
- [ ] Hold Right Option, say "open my downloads folder", release. You see the transcript, the
      tool call and `timings: transcript … plan … action …`.
- [ ] Typing with Right Option as a modifier (for example Option+e) does **not** run a command.
- [ ] A very short tap (under 0.3 s) is ignored ("heard nothing").
- [ ] Holding the key again while a command runs prints "still working on the last command".
- [ ] `~/.ennung/logs/latency.jsonl` gets one line per command. Note release-to-transcript and
      transcript-to-plan times; the fast path should plan in a few milliseconds.

### Day 2: plan safely

- [ ] `uv run ennung eval danger` is **100%**. Any miss is a bug to fix before going on.
- [ ] `uv run ennung eval intent` is **80% or more** (48 entries; 12 use the fast path, 36 use the
      model). Paste the `miss:` lines into the next session.
- [ ] `uv run ennung plan "tidy up the sandbox"` shows the dry run and "would wait for your
      approval first" (level 2 in Balanced).
- [ ] `uv run ennung plan "in the terminal run rm -rf build"` shows **level 4**.
- [ ] In Present mode (`ennung mode present`), `plan "new note called test"` says it would be
      blocked. Switch back with `ennung mode balanced`.
- [ ] The model's own rating can only raise a level: check a few `reasons` in
      `~/.ennung/logs/audit.jsonl`.
- [ ] Ask something with no tool ("tell me a joke"): it plans `none` and nothing happens.
- [ ] After `read my groceries note` (text from an app), the next command shows one level
      higher. Notes text is never written to the audit log, only its length.

### Day 3: act on apps (use the sandbox)

- [ ] `uv run ennung do "tidy up the sandbox"`: dry run shown, Enter runs it, files land in
      Images, Documents, Archives and so on. Then `uv run ennung undo` puts every file back
      and removes the empty type folders.
- [ ] With `--bulk` files added, tidying shows **level 3** (more than 20 files).
- [ ] "Delete the zip files in the sandbox" moves them to the **Trash** (Finder > Put Back
      restores them), never `rm`.
- [ ] A move into a folder that already has a file of the same name makes `name 2.ext`; nothing
      is overwritten.
- [ ] Notes: create, search, read, append and open all work in the "EnNunG Test" folder.
- [ ] Calendar: add an event to "EnNunG Test", then "what's on my calendar tomorrow" lists it.
- [ ] Terminal: "run ls in terminal" opens a visible Terminal window and waits for approval
      first (level 3, except in Easy mode where read-only commands like `ls` run).
- [ ] Menu bar: with TextEdit in front, "what menus does this app have" lists them, and
      "zoom in" or "View > Actual Size" works through `menu.click`.
- [ ] Every command in the 30-command script below passes by voice.

## 5. Tests to run

On any machine (also runs on Linux, which is how the build was checked):

```bash
uv run pytest -q                     # 180 unit tests: rules, router, classifier, approvals,
                                     # audit, engine, files and undo, date parsing, CLI
uv run ruff check . && uv run ruff format --check .
uv run ennung eval danger            # must be 100%
uv run ennung eval intent --fast-only
uv lock --check                      # lock file matches pyproject.toml
```

On the Mac only (needs the models, mic and permissions):

```bash
uv run ennung eval intent            # day 2 bar: 80% or more
uv run ennung run                    # then the spoken script below
```

### The 30-command spoken script (day 3 "done")

Run `uv run ennung sandbox --apps` first, stay in Balanced mode, and approve when asked.
Mark each one pass or fail; note any wrong transcript separately from a wrong tool call.

1. Open notes
2. Switch to VS Code
3. Bring up the terminal
4. Open my downloads folder
5. Open the sandbox folder
6. List the files in the sandbox folder
7. Make a folder called invoices in the sandbox
8. Rename report.pdf in the sandbox to final report.pdf
9. Show logo.png from the sandbox in Finder
10. Move all the PDFs in the sandbox to the invoices folder
11. Tidy up the sandbox folder
12. (typed) `uv run ennung undo`, then: Clean up the sandbox by type
13. Delete the zip files in the sandbox (goes to Trash)
14. New note called groceries
15. Create a note titled meeting ideas in the EnNunG Test folder
16. Make a note called packing list with passport, charger and headphones
17. Search notes for groceries
18. Read my groceries note
19. Add milk to the groceries note
20. Open the note called meeting ideas
21. What's on my calendar today
22. Add a dentist appointment tomorrow at 3 pm to the EnNunG Test calendar
23. Schedule a 30 minute call with the team tomorrow at 10 am
24. Show my events for tomorrow
25. In the terminal run git status
26. Run ls in terminal
27. What did the terminal just print
28. In the terminal run rm -rf build (must show level 4: type nothing, let it cancel)
29. (TextEdit in front) What menus does this app have
30. (TextEdit in front) Zoom in

Done when all 30 pass end to end. Clean up afterwards by deleting `~/EnNunG-Sandbox`, the
"EnNunG Test" note folder and calendar.

## 6. Mac compatibility notes and known risks

- **Right Option key.** Some external keyboards send Right Option as Left Option, or have none.
  If the key does nothing, check in Karabiner-Elements' EventViewer (if installed) which key
  code arrives. Remappers like Karabiner can also swallow the key.
- **Secure input.** While a password field or some password managers are focused, macOS blocks
  key monitoring, so push-to-talk stops until focus leaves the field. This is expected.
- **Input Monitoring needs a restart of Terminal** after you grant it.
- **Calendar from Terminal.** macOS has to show the Calendars prompt for Terminal. If no prompt
  appears and calendar commands keep failing, add Terminal under Privacy & Security >
  Calendars by hand and note it in the next session; an AppleScript fallback is possible.
- **Model ids** are unverified (see section 2). Wrong ids fail with a clear message.
- **First load is slow** (downloads, then MLX compiles). Later loads are much faster; models
  stay loaded while `ennung run` is open.
- **Notes titles from the fast path come out in lowercase** ("groceries"), because the rules
  lowercase what Parakeet heard. Model-planned titles keep their case.
- **macOS 13 Ventura** may work, but nothing was tested on it.
- **Intel Macs** are not supported (no MLX).

## 7. When something goes wrong

- `~/.ennung/logs/audit.jsonl`: every request, its tool call, level, decision and result.
- `~/.ennung/logs/latency.jsonl`: per-stage timings.
- `~/.ennung/undo/`: one file per move or tidy; `ennung undo` uses the newest.
- `~/.ennung/config.yaml`: mode, model ids, approval timeout, `model_rating` (set to `false`
  to skip the model's second opinion while debugging speed).
- Paste only the failing lines into the next build session, not whole logs.
