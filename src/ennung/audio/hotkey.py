"""Push-to-talk: hold Right Option to speak, release to run.

Adapted from Pesu's hotkey (MIT, same author). A Quartz event tap on the main thread reads raw
key codes, with no keyboard-layout lookups (those crash off the main thread on macOS 14+).
Quartz is imported lazily so tests never touch the OS. Keys pressed while Right Option is held
still reach the focused app, so Option+letter typing keeps working.
"""

from __future__ import annotations

import enum
import sys
from collections.abc import Callable

RIGHT_OPTION = 61  # kVK_RightOption
RIGHT_OPTION_FLAG = 0x40  # NX_DEVICERALTKEYMASK: set only while Right Option is down

PANES = ("Accessibility", "Input Monitoring")


class Action(enum.Enum):
    PRESS = "press"  # Right Option went down: start listening
    RELEASE = "release"  # Right Option went up: stop and run
    CHORD = "chord"  # another key while Right Option is held: the user is typing, not talking


class HotkeyState:
    """Turns raw key events into actions. Pure logic, no OS calls."""

    def __init__(self) -> None:
        self.held = False

    def flags_changed(self, keycode: int, flags: int) -> Action | None:
        if keycode != RIGHT_OPTION:
            return None
        down = bool(flags & RIGHT_OPTION_FLAG)
        if down == self.held:
            return None
        self.held = down
        return Action.PRESS if down else Action.RELEASE

    def key_down(self, keycode: int) -> Action | None:
        return Action.CHORD if self.held else None


def permission_message(panes: list[str] | tuple[str, ...]) -> str:
    names = " and ".join(panes)
    return (
        f"EnNunG needs {names} permission. In System Settings > Privacy & Security > {names}, "
        "turn on the app running EnNunG (your terminal), then quit and reopen it."
    )


def check_permissions() -> None:
    """Raise PermissionError naming every missing privacy pane, after asking macOS to prompt."""
    import Quartz

    missing = []
    if not Quartz.CGPreflightPostEventAccess():
        Quartz.CGRequestPostEventAccess()
        missing.append(PANES[0])
    if not Quartz.CGPreflightListenEventAccess():
        Quartz.CGRequestListenEventAccess()
        missing.append(PANES[1])
    if missing:
        raise PermissionError(permission_message(missing))


class HotkeyTap:
    """A listen-only Quartz event tap that reports push-to-talk actions."""

    def __init__(self, on_action: Callable[[Action], None]) -> None:
        self.on_action = on_action
        self.state = HotkeyState()
        self._tap = None

    def run(self) -> None:
        """Listen until interrupted (Ctrl+C raises KeyboardInterrupt). Call on the main thread."""
        import Quartz

        mask = Quartz.CGEventMaskBit(Quartz.kCGEventFlagsChanged) | Quartz.CGEventMaskBit(
            Quartz.kCGEventKeyDown
        )
        self._tap = Quartz.CGEventTapCreate(
            Quartz.kCGSessionEventTap,
            Quartz.kCGHeadInsertEventTap,
            Quartz.kCGEventTapOptionListenOnly,
            mask,
            self._callback,
            None,
        )
        if self._tap is None:
            raise PermissionError(permission_message(PANES))
        source = Quartz.CFMachPortCreateRunLoopSource(None, self._tap, 0)
        Quartz.CFRunLoopAddSource(
            Quartz.CFRunLoopGetCurrent(), source, Quartz.kCFRunLoopCommonModes
        )
        Quartz.CGEventTapEnable(self._tap, True)
        while True:
            # Short slices give Python a chance to deliver Ctrl+C.
            Quartz.CFRunLoopRunInMode(Quartz.kCFRunLoopDefaultMode, 0.5, False)

    def _callback(self, proxy, event_type, event, refcon):
        try:
            self._handle(event_type, event)
        except Exception as e:  # never break the user's typing because of a bug
            print(f"hotkey error: {e}", file=sys.stderr)
        return event

    def _handle(self, event_type, event) -> None:
        import Quartz

        if event_type in (
            Quartz.kCGEventTapDisabledByTimeout,
            Quartz.kCGEventTapDisabledByUserInput,
        ):
            Quartz.CGEventTapEnable(self._tap, True)
            return
        keycode = Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventKeycode)
        action = None
        if event_type == Quartz.kCGEventFlagsChanged:
            action = self.state.flags_changed(keycode, Quartz.CGEventGetFlags(event))
        elif event_type == Quartz.kCGEventKeyDown:
            action = self.state.key_down(keycode)
        if action is not None:
            self.on_action(action)
