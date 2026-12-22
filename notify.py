"""Desktop notifications sent by the server, so they arrive even with no browser open.

On macOS, terminal-notifier is used when it's installed: clicking a notification jumps
to that session. Without it, or while macOS isn't allowing it, plain macOS notifications
are sent instead. On Linux, notify-send.

macOS only asks "Allow notifications?" for an app that has been opened through Launch
Services at least once, which a command-line call never does. register() opens
terminal-notifier that way so it shows up in System Settings and macOS can ask.
"""

from __future__ import annotations

import os
import platform
import shlex
import shutil
import subprocess

from hosts import SESSION_ID

CANDIDATES = ("/opt/homebrew/bin/terminal-notifier", "/usr/local/bin/terminal-notifier")
BUNDLE_ID = "fr.julienxx.oss.terminal-notifier"
SETTINGS = "x-apple.systempreferences:com.apple.Notifications-Settings.extension"

last_error = ""          # why the last terminal-notifier attempt failed; cleared by the next success
_registered = False      # register() runs at most once per server run on its own


def terminal_notifier() -> str | None:
    found = shutil.which("terminal-notifier")
    if found:
        return found
    for path in CANDIDATES:
        if os.access(path, os.X_OK):
            return path
    return None


def app_bundle() -> str | None:
    """terminal-notifier's .app (Homebrew's command is a link into it)."""
    cmd = terminal_notifier()
    if not cmd:
        return None
    real = os.path.realpath(cmd)
    i = real.find(".app/")
    return real[: i + 4] if i >= 0 else None


def blocked() -> bool:
    return any(w in last_error.lower() for w in ("not allowed", "turned off", "permission"))


def method() -> dict:
    """How notifications are delivered here, and what (if anything) is in the way.

    state: "ok", "blocked" (macOS hasn't allowed terminal-notifier), "failed", "plain"
    (no terminal-notifier: plain macOS notifications), "linux", or "none".
    """
    if platform.system() == "Darwin":
        if terminal_notifier():
            if last_error and blocked():
                return {"tool": "terminal-notifier", "state": "blocked", "clickOpens": False,
                        "problem": "macOS isn't letting terminal-notifier show notifications, so plain ones are sent "
                                   "instead and clicking them won't open the session."}
            if last_error:
                return {"tool": "terminal-notifier", "state": "failed", "clickOpens": False,
                        "problem": f"terminal-notifier failed ({last_error[:160]}), so plain notifications are sent instead."}
            return {"tool": "terminal-notifier", "state": "ok", "clickOpens": True}
        brew = bool(shutil.which("brew") or os.access("/opt/homebrew/bin/brew", os.X_OK))
        return {"tool": "macos", "state": "plain", "clickOpens": False, "brew": brew}
    if shutil.which("notify-send"):
        return {"tool": "notify-send", "state": "linux", "clickOpens": False}
    return {"tool": "", "state": "none", "clickOpens": False,
            "problem": "No way to send desktop notifications here. On Linux, install libnotify (notify-send)."}


def register() -> bool:
    """Open terminal-notifier once as an app so it appears in System Settings and macOS can ask to allow it."""
    global _registered
    _registered = True
    bundle = app_bundle()
    if not bundle:
        return False
    try:
        return subprocess.run(["open", bundle, "--args", "-title", "Claude Board",
                               "-message", "Allow notifications so sessions can tell you when they need you."],
                              capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def open_settings(bundle_id: str = BUNDLE_ID) -> None:
    try:
        subprocess.run(["open", f"{SETTINGS}?id={bundle_id}" if bundle_id else SETTINGS], capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        pass


def send(title: str, body: str, session_id: str = "", port: int = 0, sound: bool = True) -> bool:
    """Send one notification. terminal-notifier first; if it fails, a plain one so nothing is lost."""
    global last_error
    title, body = title[:120], body[:240]
    how = method()["tool"]
    try:
        if how == "terminal-notifier":
            args = [terminal_notifier(), "-title", title, "-message", body or " "] + (["-sound", "default"] if sound else [])
            if session_id and SESSION_ID.match(session_id):
                args += ["-group", session_id]
                if port:
                    # Clicking asks the running server to open that session, exactly like the page's Open button.
                    args += ["-execute", " ".join(shlex.quote(a) for a in [
                        "/usr/bin/curl", "-s", "-X", "POST", "-H", f"Origin: http://127.0.0.1:{port}",
                        "-H", "Content-Type: application/json", "-d", f'{{"id":"{session_id}"}}',
                        f"http://127.0.0.1:{port}/api/focus"])]
            out = subprocess.run(args, capture_output=True, text=True, timeout=10)
            if out.returncode == 0:
                last_error = ""
                return True
            last_error = " ".join((out.stderr or out.stdout).split()) or f"exit code {out.returncode}"
            if blocked() and not _registered:
                register()  # first time: get it listed in System Settings so macOS can ask
            how = "macos"  # fall back below
        if how == "macos":
            # Title and text go in as arguments, never pasted into the script.
            script = ("on run argv\ndisplay notification (item 2 of argv) with title (item 1 of argv)"
                      + (' sound name "Glass"' if sound else "") + "\nend run")
            return subprocess.run(["osascript", "-e", script, title, body], capture_output=True, timeout=10).returncode == 0
        if how == "notify-send":
            return subprocess.run(["notify-send", title, body], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False
    return False
