"""Health check and one-time setup.

    python3 server.py --doctor   # check everything, send one test notification, change nothing
    python3 server.py --setup    # the same, plus fix what can be fixed and open the right settings

Each check says what's working and, when something isn't, exactly what to do about it.
"""

from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import config
import hosts
import notify
import sessions

LABEL = "local.claude-sessions"
AGENT = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
MAC = platform.system() == "Darwin"


@dataclass
class Check:
    status: str            # "ok", "warn", "fail" or "info"
    title: str
    detail: str
    fix: list[str] = field(default_factory=list)


def _run(cmd: list[str], timeout: int = 15) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None


def check_python() -> Check:
    v = sys.version_info
    if v < (3, 9):
        return Check("fail", "Python", f"{platform.python_version()} is too old.", ["Install Python 3.9 or newer."])
    return Check("ok", "Python", platform.python_version())


def check_claude() -> Check:
    claude = sessions.find_claude()
    if not claude:
        return Check("fail", "Claude Code", "The claude command wasn't found.",
                     ["Install Claude Code: https://docs.claude.com/en/docs/claude-code",
                      "Or make sure `claude` is on the PATH of the shell you start this from."])
    version = (_run([claude, "--version"]) or subprocess.CompletedProcess([], 1, "", "")).stdout.strip()
    out = _run([claude, "agents", "--json"])
    if not out or out.returncode != 0:
        return Check("fail", "Claude Code", f"{claude} ({version or 'unknown version'}) can't list sessions.",
                     ["This needs a Claude Code version with `claude agents`. Run: claude update"])
    try:
        count = len(json.loads(out.stdout or "[]"))
    except ValueError:
        return Check("fail", "Claude Code", "`claude agents --json` didn't return a list.", ["Run: claude update"])
    return Check("ok", "Claude Code", f"{version or claude}. {count} session{'s' if count != 1 else ''} running now.")


def check_port(port: int) -> Check:
    url = f"http://127.0.0.1:{port}/api/sessions"
    try:
        with urllib.request.urlopen(url, timeout=3) as r:
            json.load(r)
        return Check("ok", "Server", f"Running at http://127.0.0.1:{port}/")
    except urllib.error.HTTPError:
        return Check("fail", "Server", f"Something else is using port {port}.",
                     [f"Start this on another port: python3 server.py --port {port + 1}",
                      "Or set \"port\" in ~/.config/claude-sessions/config.json."])
    except (OSError, ValueError):
        return Check("info", "Server", "Not running.", ["Start it: python3 server.py"])


def check_notifications(send_test: bool, fix: bool) -> list[Check]:
    if not MAC:
        how = notify.method()
        if how["state"] == "linux":
            return [Check("ok", "Notifications", "notify-send is available. Clicking a notification won't open the session.")]
        return [Check("warn", "Notifications", "No desktop notifications on this system.",
                      ["Install libnotify (the notify-send command), or use browser notifications from the bell on the page."])]
    out = []
    if not config.load()["mac_notifications"]:
        out.append(Check("info", "Notifications", "Desktop notifications are switched off in the page's bell menu."))
        return out
    if not notify.terminal_notifier():
        brew = bool(_run(["which", "brew"]) and _run(["which", "brew"]).returncode == 0) or os.path.exists("/opt/homebrew/bin/brew")
        out.append(Check("warn", "Click to open", "terminal-notifier isn't installed, so notifications are plain macOS "
                         "ones and clicking them won't open the session.",
                         ["brew install terminal-notifier" if brew else
                          "Install Homebrew (https://brew.sh), then: brew install terminal-notifier",
                          "Then run: python3 server.py --setup"]))
    if not send_test:
        out.append(Check("info", "Notifications", "Not tested. Run python3 server.py --doctor to send a test."))
        return out
    sent = notify.send("Claude Board", "This is a test. If you can read it, notifications work.")
    how = notify.method()
    if how["state"] == "blocked":
        steps = ["Open System Settings › Notifications › terminal-notifier.",
                 "Turn on “Allow notifications” and choose Banners (or Alerts to keep them on screen).",
                 "Run python3 server.py --doctor again to confirm."]
        if fix:
            notify.register()
            notify.open_settings()
            steps[0] += " (Opened for you. If it isn't in the list yet, a macOS prompt to allow it may appear instead.)"
        out.append(Check("fail", "Notifications", "macOS is blocking terminal-notifier. Plain notifications are sent "
                         "instead, and clicking them won't open the session.", steps))
    elif how["state"] == "failed":
        out.append(Check("warn", "Notifications", how.get("problem", "terminal-notifier failed."),
                         ["Reinstall it: brew reinstall terminal-notifier"]))
    elif not sent:
        out.append(Check("fail", "Notifications", "macOS refused to show a notification.",
                         ["Open System Settings › Notifications and allow Script Editor (it shows plain notifications)."]))
    else:
        what = "Clicking one opens the session." if how["clickOpens"] else "Clicking them won't open the session."
        out.append(Check("ok", "Notifications", f"Test sent with {how['tool'].replace('macos', 'macOS')}. {what}",
                         ["Didn't see it? Check that Focus / Do Not Disturb is off (Control Center, top right),",
                          "and that the style is Banners or Alerts in System Settings › Notifications › "
                          + ("terminal-notifier." if how["tool"] == "terminal-notifier" else "Script Editor.")]))
    return out


def check_terminal_control() -> Check:
    if not MAC:
        return Check("info", "Open tab", "Jumping to a session's tab works on macOS only.")
    running = _run(["osascript", "-e", 'application "Terminal" is running'])  # asks macOS; doesn't launch it
    if not running or running.stdout.strip() != "true":
        return Check("info", "Terminal control", "Terminal isn't running, so this wasn't checked.")
    out = _run(["osascript", "-e", 'tell application "Terminal" to count windows'])
    if out and out.returncode == 0:
        return Check("ok", "Terminal control", "Allowed. Open tab can find your Terminal tabs.")
    err = (out.stderr if out else "") or ""
    if "-1743" in err or "not authorized" in err.lower():
        return Check("fail", "Terminal control", "macOS isn't letting this tool control Terminal.",
                     ["System Settings › Privacy & Security › Automation.",
                      "Under the app you start the server from (Terminal, iTerm2, …), turn on “Terminal”.",
                      "Or run: tccutil reset AppleEvents, then click Open tab and choose Allow."])
    return Check("warn", "Terminal control", f"Couldn't check: {err.strip()[:160] or 'unknown error'}")


def check_switcher(fix: bool) -> Check:
    if not MAC:
        return Check("info", "Tab switcher", "Not needed outside macOS.")
    built = ""
    if not hosts.SWITCHER.exists():
        if not fix:
            return Check("warn", "Tab switcher", "Not built yet. Open tab can bring Terminal's window forward, but not "
                         "pick the exact tab.", ["Run: python3 server.py --setup"])
        error = hosts.build_switcher()
        if error:
            return Check("fail", "Tab switcher", f"Couldn't build it: {error}",
                         ["Make sure Xcode command line tools are installed: xcode-select --install"])
        built = "Built. "
    # The helper writes its log only when macOS lets it read Terminal's menu. A log older than the
    # helper itself proves nothing: a rebuilt helper has to be allowed again.
    if hosts.MENU_LOG.exists() and hosts.MENU_LOG.stat().st_mtime > hosts.SWITCHER.stat().st_mtime:
        return Check("ok", "Tab switcher", f"{built}Allowed in Accessibility, and has switched tabs before.")
    return Check("warn", "Tab switcher", f"{built}Not confirmed yet. Terminal can't switch between its own tabs, so a "
                 "tiny helper does it, and macOS needs to allow it once.",
                 ["On the page, click “Open in Terminal” on any card.",
                  "macOS asks to allow “Claude Tab Switcher” to control your computer: choose Open System Settings.",
                  "In Privacy & Security › Accessibility, switch on Claude Tab Switcher, then click Open again.",
                  "Only this helper gets the permission, not Terminal."])


def check_login_item(port: int) -> Check:
    if not MAC:
        return Check("info", "Start at login", "Use a systemd user service to start server.py at login.")
    if AGENT.exists():
        return Check("ok", "Start at login", "Installed. It starts when you log in.")
    return Check("info", "Start at login", "Not set up.", [f"Optional: python3 server.py --install{'' if port == 47411 else f' --port {port}'}"])


def run(send_test: bool = False, fix: bool = False, port: int | None = None) -> list[Check]:
    port = port or config.load()["port"]
    checks = [check_python(), check_claude(), check_port(port)]
    checks += check_notifications(send_test, fix)
    checks += [check_terminal_control(), check_switcher(fix), check_login_item(port)]
    return checks


def report(checks: list[Check], heading: str) -> int:
    color = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
    paint = {"ok": ("✓", "32"), "warn": ("!", "33"), "fail": ("✗", "31"), "info": ("·", "90")}
    print(f"\n{heading}\n")
    width = max(len(c.title) for c in checks) + 2
    for c in checks:
        mark, code = paint[c.status]
        mark = f"\033[{code}m{mark}\033[0m" if color else mark
        print(f"  {mark} {c.title.ljust(width)}{c.detail}")
        for line in c.fix:
            print(f"    {' ' * width}{line}")
    failed = sum(c.status == "fail" for c in checks)
    warned = sum(c.status == "warn" for c in checks)
    print()
    if failed:
        print(f"{failed} thing{'s' if failed > 1 else ''} to fix (✗), shown above.")
    elif warned:
        print("Working, with a few optional improvements (!) above.")
    else:
        print("All good.")
    print()
    return 1 if failed else 0


def startup_notes(port: int) -> list[str]:
    """A few quick, silent checks for the server's start-up message (no test notification)."""
    notes = []
    for c in (check_claude(), check_switcher(False), *check_notifications(False, False)):
        if c.status in ("fail", "warn"):
            notes.append(f"{c.title}: {c.detail}")
    if notes:
        notes.append("Run `python3 server.py --setup` for a guided fix.")
    return notes
