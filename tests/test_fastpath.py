import pytest

from ennung.brain.fastpath import match, normalise


def test_normalise_strips_filler_and_full_stop():
    assert normalise("  Please, open my Downloads folder. ") == "open my downloads folder"
    assert normalise("Hey, open notes please") == "open notes"


@pytest.mark.parametrize(
    "said, tool, args",
    [
        ("Open my downloads folder.", "finder.open", {"path": "~/Downloads"}),
        ("go to the desktop", "finder.open", {"path": "~/Desktop"}),
        ("open the sandbox folder", "finder.open", {"path": "~/EnNunG-Sandbox"}),
        ("tidy up my downloads", "finder.tidy", {"folder": "~/Downloads"}),
        ("clean up the desktop by type", "finder.tidy", {"folder": "~/Desktop"}),
        ("new note called groceries", "notes.create", {"title": "groceries"}),
        ("what's on my calendar today", "calendar.list_events", {"day": "today"}),
        ("what is on tomorrow", "calendar.list_events", {"day": "tomorrow"}),
        ("Open Notes.", "app.open", {"app": "notes"}),
        ("switch to vs code", "app.open", {"app": "vs code"}),
        ("launch google chrome", "app.open", {"app": "google chrome"}),
    ],
)
def test_rules(said, tool, args):
    call = match(said)
    assert call is not None and call.tool == tool and call.args == args


@pytest.mark.parametrize(
    "said",
    [
        "open the terminal and run ls",
        "open a new note",
        "open a new tab in chrome",
        "start the timer for ten minutes",
        "email the team the deck",
        "delete everything in downloads",
        "open my downloads folder and delete the zips",
    ],
)
def test_longer_asks_go_to_the_model(said):
    assert match(said) is None
