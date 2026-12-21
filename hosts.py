"""Which app each session runs in, and how to bring it to the front.

Terminal.app and iTerm2 can be switched to the exact tab, WezTerm and kitty to the
exact pane. Editors (VS Code, Cursor, …) and everything else are brought to the
front; the page says so instead of pretending it found the panel.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

SWITCHER = Path(__file__).with_name("Claude Tab Switcher.app")
TARGET = Path.home() / "Library" / "Caches" / "claude-sessions" / "target"
TTY = re.compile(r"^/dev/ttys?\d{1,4}$")
SESSION_ID = re.compile(r"^[0-9A-Za-z][0-9A-Za-z_-]{3,63}$")

# App bundle name -> (kind, label shown on the page)
APPS = {
    "Terminal": ("terminal", "Terminal"),
    "iTerm": ("iterm", "iTerm2"), "iTerm2": ("iterm", "iTerm2"),
    "WezTerm": ("wezterm", "WezTerm"),
    "kitty": ("kitty", "kitty"),
    "Ghostty": ("app", "Ghostty"), "Warp": ("app", "Warp"), "Alacritty": ("app", "Alacritty"),
    "Hyper": ("app", "Hyper"), "Tabby": ("app", "Tabby"),
    "Visual Studio Code": ("editor", "VS Code"), "Visual Studio Code - Insiders": ("editor", "VS Code Insiders"),
    "Code": ("editor", "VS Code"), "VSCodium": ("editor", "VSCodium"),
    "Cursor": ("editor", "Cursor"), "Windsurf": ("editor", "Windsurf"), "Zed": ("editor", "Zed"),
    "Claude": ("claude", "Claude app"),
}
JETBRAINS = ("IntelliJ IDEA", "PyCharm", "WebStorm", "GoLand", "PhpStorm", "RubyMine", "CLion", "Rider",
             "DataGrip", "RustRover", "Android Studio", "Fleet")


def process_table() -> dict[int, tuple[int, str, str]]:
    """pid -> (parent pid, tty, command path), from one `ps` call."""
    try:
        out = subprocess.run(["ps", "-axo", "pid=,ppid=,tty=,comm="], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return {}
    table = {}
    for line in out.stdout.splitlines():
        parts = line.split(None, 3)
        if len(parts) < 4 or not parts[0].isdigit() or not parts[1].isdigit():
            continue
        tty = parts[2]
        table[int(parts[0])] = (int(parts[1]), f"/dev/{tty}" if tty not in ("??", "-") else "", parts[3])
    return table


def _bundle(command: str) -> tuple[str, str] | None:
    """The outermost .app a command lives in: (bundle path, bundle name)."""
    i = command.find(".app/")
    if i < 0:
        return None
    path = command[: i + 4]
    return path, os.path.basename(path)[:-4]


def host_of(pid: int | None, table: dict) -> dict:
    """Walk up the process tree to the app the session runs in."""
    seen = set()
    while pid and pid not in seen and pid in table:
        seen.add(pid)
        ppid, _, command = table[pid]
        name = os.path.basename(command)
        if name == "tmux" or name.startswith("tmux:"):
            return {"kind": "tmux", "app": "tmux", "path": ""}
        found = _bundle(command)
        if found and found[1] == "claude":
            found = None  # Claude Code's own CLI bundle (the desktop app ships one); keep walking up
        if found:
            path, bundle = found
            if bundle in APPS:
                kind, label = APPS[bundle]
            elif bundle.startswith(JETBRAINS):
                kind, label = "editor", bundle
            else:
                kind, label = "app", bundle
            return {"kind": kind, "app": label, "path": path}
        pid = ppid
    return {"kind": "", "app": "", "path": ""}


SWITCHER_SOURCE = Path(__file__).with_name("switcher.applescript")
SWITCHER_ID = "local.claude-sessions.tab-switcher"
MENU_LOG = TARGET.with_name("menu.txt")  # the helper writes this only when macOS lets it read Terminal's menu


def build_switcher() -> str | None:
    """Compile the tab switcher helper from switcher.applescript. Returns an error message, or None.

    It's a tiny background app (no Dock icon) that holds the Accessibility permission, so
    Terminal itself never needs it. Rebuilding gives it a new signature, which means macOS
    asks for the permission again, so this only runs when the app is missing.
    """
    if SWITCHER.exists():
        return None
    if not SWITCHER_SOURCE.exists():
        return f"{SWITCHER_SOURCE.name} is missing."
    plist = SWITCHER / "Contents" / "Info.plist"
    steps = [
        ["osacompile", "-o", str(SWITCHER), str(SWITCHER_SOURCE)],
        ["/usr/libexec/PlistBuddy", "-c", "Add :LSUIElement bool true", str(plist)],
        ["/usr/libexec/PlistBuddy", "-c", f"Set :CFBundleIdentifier {SWITCHER_ID}", str(plist)],
        ["codesign", "--force", "--sign", "-", str(SWITCHER)],
    ]
    for step in steps:
        try:
            out = subprocess.run(step, capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.SubprocessError) as exc:
            return f"{step[0]} failed: {exc}"
        if out.returncode and "Set :CFBundleIdentifier" in " ".join(step):
            out = subprocess.run(["/usr/libexec/PlistBuddy", "-c", f"Add :CFBundleIdentifier string {SWITCHER_ID}",
                                  str(plist)], capture_output=True, text=True, timeout=10)
        if out.returncode:
            return f"{Path(step[0]).name} failed: {(out.stderr or out.stdout).strip()[:200]}"
    return None


def _osascript(script: str, *args: str) -> tuple[int, str, str]:
    try:
        out = subprocess.run(["osascript", "-e", script, *args], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, "", str(exc)
    return out.returncode, out.stdout.strip(), out.stderr.strip()


def _activate(path: str) -> bool:
    if not path:
        return False
    try:
        return subprocess.run(["open", "-a", path], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _write_target(text: str) -> None:
    """Hand the tab title to the switcher helper: atomic, and readable only by you."""
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=TARGET.parent, prefix=".target-")
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.chmod(tmp, 0o600)
    os.replace(tmp, TARGET)


def switch_target(title: str) -> str:
    """Three lines for the switcher: full title, "folder — ", session title without its spinner."""
    parts = title.split(" — ")
    prefix = f"{parts[0]} — " if len(parts) > 1 else title
    core = re.sub(r"^[^\w(]+", "", parts[1]).strip() if len(parts) > 2 else ""
    return f"{title}\n{prefix}\n{core}\n"


TERMINAL_SCRIPT = '''on run argv
  set want to item 1 of argv
  tell application "Terminal"
    repeat with w in windows
      repeat with t in tabs of w
        if tty of t is want then
          -- "w" means "the window at this position", which changes once it moves; hold on to its id
          set wid to id of w
          set wname to name of w
          set selected of t to true
          set index of window id wid to 1
          activate
          return "ok:" & wname
        end if
      end repeat
    end repeat
  end tell
  return "missing"
end run'''

ITERM_SCRIPT = '''on run argv
  set want to item 1 of argv
  tell application "iTerm2"
    repeat with w in windows
      repeat with t in tabs of w
        repeat with s in sessions of t
          if tty of s is want then
            select w
            tell t to select
            tell s to select
            activate
            return "ok"
          end if
        end repeat
      end repeat
    end repeat
  end tell
  return "missing"
end run'''


def _terminal(tty: str) -> tuple[str | None, str | None]:
    code, out, err = _osascript(TERMINAL_SCRIPT, tty)
    if code != 0:
        return err or "Couldn't reach Terminal.", None
    if out == "missing":
        return "Couldn't find this session's tab in Terminal.", None
    if out.startswith("ok:") and SWITCHER.exists():
        # Terminal brought the right window group forward; the helper picks the tab inside it,
        # since Terminal's scripting can't switch between native tabs.
        _write_target(switch_target(out[3:]))
        subprocess.run(["open", str(SWITCHER)], capture_output=True, timeout=10)
    elif out.startswith("ok:"):
        return None, "Brought Terminal's window forward. To switch to the exact tab, install the tab switcher helper."
    return None, None


def _iterm(tty: str) -> tuple[str | None, str | None]:
    code, out, err = _osascript(ITERM_SCRIPT, tty)
    if code != 0:
        return err or "Couldn't reach iTerm2.", None
    return ("Couldn't find this session's tab in iTerm2.", None) if out == "missing" else (None, None)


def _wezterm(tty: str, path: str) -> tuple[str | None, str | None]:
    cli = shutil.which("wezterm") or (f"{path}/Contents/MacOS/wezterm" if path else "")
    try:
        panes = json.loads(subprocess.run([cli, "cli", "list", "--format", "json"], capture_output=True,
                                          text=True, timeout=10).stdout or "[]")
        pane = next(p["pane_id"] for p in panes if p.get("tty_name") == tty)
        subprocess.run([cli, "cli", "activate-pane", "--pane-id", str(pane)], capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError, ValueError, StopIteration, KeyError, TypeError):
        _activate(path)
        return None, "Brought WezTerm to the front, but couldn't pick the pane."
    _activate(path)
    return None, None


def _kitty(pid: int, path: str) -> tuple[str | None, str | None]:
    cli = shutil.which("kitty") or (f"{path}/Contents/MacOS/kitty" if path else "")
    try:
        ok = subprocess.run([cli, "@", "focus-window", "--match", f"pid:{pid}"], capture_output=True,
                            timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        ok = False
    _activate(path)
    return (None, None) if ok else (None, "Brought kitty to the front. Turn on allow_remote_control to jump to the exact window.")


def looking_at(session: dict) -> bool:
    """True if this session's Terminal or iTerm2 tab is the one on screen right now (best effort)."""
    host = session.get("host") or {}
    tty = session.get("tty") or ""
    if host.get("kind") not in ("terminal", "iterm") or not TTY.match(tty):
        return False
    try:
        front = subprocess.run(["lsappinfo", "info", "-only", "name", "front"], capture_output=True,
                               text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    if host["kind"] == "terminal" and '"Terminal"' in front:
        code, out, _ = _osascript('tell application "Terminal" to return tty of selected tab of front window')
    elif host["kind"] == "iterm" and '"iTerm2"' in front:
        code, out, _ = _osascript('tell application "iTerm2" to return tty of current session of current window')
    else:
        return False
    return code == 0 and out == tty


def focus(session: dict) -> tuple[str | None, str | None]:
    """Bring a session to the front. Returns (error, note); a note explains a partial jump."""
    if session.get("kind") == "background":
        sid = str(session.get("id") or "")
        if not SESSION_ID.match(sid):
            return "This background session has an unexpected id.", None
        code, _, err = _osascript('on run argv\ntell application "Terminal"\nactivate\n'
                                  'do script "claude attach " & item 1 of argv\nend tell\nend run', sid)
        return (err or "Couldn't open Terminal.", None) if code else (None, "Attached in a new Terminal window.")

    host = session.get("host") or {}
    kind, app, path = host.get("kind", ""), host.get("app", ""), host.get("path", "")
    tty = session.get("tty") or ""
    if tty and not TTY.match(tty):
        tty = ""

    if kind == "terminal" and tty:
        return _terminal(tty)
    if kind == "iterm" and tty:
        return _iterm(tty)
    if kind == "wezterm" and tty:
        return _wezterm(tty, path)
    if kind == "kitty" and session.get("pid"):
        return _kitty(int(session["pid"]), path)
    if kind == "editor" and _activate(path):
        return None, f"Brought {app} to the front. The session is in its terminal panel for {session.get('project') or 'this project'}."
    if kind == "claude" and _activate(path):
        return None, "Brought the Claude app to the front."
    if kind == "tmux":
        return "This session runs inside tmux, which can't be switched to from here.", None
    if path and _activate(path):
        return None, f"Brought {app} to the front."
    return "Couldn't tell which app this session is running in.", None
