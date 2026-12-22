"""Which app each session runs in, and how to bring it to the front.

Terminal.app and iTerm2 can be switched to the exact tab, WezTerm and kitty to the
exact pane. Editors (VS Code, Cursor, …) and everything else are brought to the
front; the page says so instead of pretending it found the panel.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

import config

# The helper lives outside the project folder, so a `git pull` or a session working in the
# repo never touches the app that holds the Accessibility permission.
SWITCHER = config.SUPPORT_DIR / "Claude Tab Switcher.app"
LEGACY_SWITCHER = Path(__file__).with_name("Claude Tab Switcher.app")  # where versions before 0.2 built it
TARGET = config.CACHE_DIR / "target"
RESULT = config.CACHE_DIR / "result"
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
SWITCHER_ID = "local.claude-board.tab-switcher"
MENU_LOG = TARGET.with_name("menu.txt")  # the helper writes this only when macOS lets it read Terminal's menu
SOURCE_KEY = "ClaudeBoardSource"         # hash of the AppleScript the helper was built from, in its Info.plist


def source_hash() -> str:
    try:
        return hashlib.sha256(SWITCHER_SOURCE.read_bytes()).hexdigest()[:16]
    except OSError:
        return ""


def switcher_outdated() -> bool:
    """True when the helper was built from an older switcher.applescript (or before versions were recorded)."""
    if not SWITCHER.exists():
        return False
    try:
        out = subprocess.run(["/usr/libexec/PlistBuddy", "-c", f"Print :{SOURCE_KEY}",
                              str(SWITCHER / "Contents" / "Info.plist")], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    return out.returncode != 0 or out.stdout.strip() != source_hash()


def build_switcher(rebuild: bool = False) -> str | None:
    """Compile the tab switcher helper from switcher.applescript. Returns an error message, or None.

    It's a tiny background app (no Dock icon) that holds the Accessibility permission, so
    Terminal itself never needs it. Rebuilding gives it a new signature, which means macOS
    asks for the permission again, so it only happens when the app is missing, or when
    `--setup` finds it was built from an older version of the script.
    """
    if SWITCHER.exists() and not rebuild:
        return None
    if not SWITCHER_SOURCE.exists():
        return f"{SWITCHER_SOURCE.name} is missing."
    if SWITCHER.exists():
        shutil.rmtree(SWITCHER)
    SWITCHER.parent.mkdir(parents=True, exist_ok=True)
    plist = SWITCHER / "Contents" / "Info.plist"
    steps = [
        ["osacompile", "-o", str(SWITCHER), str(SWITCHER_SOURCE)],
        ["/usr/libexec/PlistBuddy", "-c", "Add :LSUIElement bool true", str(plist)],
        ["/usr/libexec/PlistBuddy", "-c", f"Set :CFBundleIdentifier {SWITCHER_ID}", str(plist)],
        ["/usr/libexec/PlistBuddy", "-c", f"Add :{SOURCE_KEY} string {source_hash()}", str(plist)],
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


def switch_target(title: str, nonce: str = "") -> str:
    """Lines for the switcher: full title, "folder — ", session title without its spinner, request id."""
    parts = title.split(" — ")
    prefix = f"{parts[0]} — " if len(parts) > 1 else title
    core = re.sub(r"^[^\w(]+", "", parts[1]).strip() if len(parts) > 2 else ""
    return f"{title}\n{prefix}\n{core}\n{nonce}\n"


def read_result(nonce: str, wait: float = 4.0) -> tuple[str, str]:
    """What the switcher did with request `nonce`: (outcome, detail), or ("timeout", "")."""
    end = time.time() + wait
    while time.time() < end:
        try:
            lines = RESULT.read_text().split("\n")
        except OSError:
            lines = []
        if len(lines) >= 2 and lines[0] == nonce:
            return lines[1].strip(), (lines[2] if len(lines) > 2 else "").strip()
        time.sleep(0.1)
    return "timeout", ""


SWITCH_NOTES = {
    "ambiguous": "Brought Terminal forward, but two tabs have the same title, so pick the tab yourself.",
    "notfound": "Brought Terminal's window forward, but couldn't find the tab in its Window menu.",
    "error": "Brought Terminal's window forward, but the tab switcher hit an error: {detail}",
    "timeout": "Brought Terminal's window forward. The tab switcher didn't answer: if macOS asked about "
               "Accessibility, allow Claude Tab Switcher and click Open again.",
}
DENIED = ("macOS hasn't allowed Claude Tab Switcher to pick Terminal tabs yet. In System Settings › Privacy & "
          "Security › Accessibility, switch on Claude Tab Switcher, then click Open again.")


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
    if not out.startswith("ok:"):
        return None, None
    # Terminal brought the right window group forward; the helper picks the tab inside it,
    # since Terminal's scripting can't switch between native tabs. It's built the first time
    # it's needed, so people who don't use Terminal.app never get it.
    error = build_switcher() if not SWITCHER.exists() else None
    if error:
        return None, f"Brought Terminal's window forward. Couldn't build the tab switcher: {error}"
    nonce = uuid.uuid4().hex[:12]
    _write_target(switch_target(out[3:], nonce))
    subprocess.run(["open", str(SWITCHER)], capture_output=True, timeout=10)
    outcome, detail = read_result(nonce)
    if outcome == "clicked":
        return None, None
    if outcome == "denied":
        return DENIED, None
    return None, SWITCH_NOTES.get(outcome, SWITCH_NOTES["error"]).format(detail=detail[:160] or "unknown")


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


TMUX_ID = re.compile(r"^[%@$]\d{1,6}$")


def _tmux_bin() -> str | None:
    found = shutil.which("tmux")
    if found:
        return found
    return next((p for p in ("/opt/homebrew/bin/tmux", "/usr/local/bin/tmux") if os.access(p, os.X_OK)), None)


def _lines(cmd: list[str]) -> list[list[str]]:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return []
    return [line.split("\t") for line in out.stdout.splitlines() if line.strip()] if out.returncode == 0 else []


def _tmux(tty: str) -> tuple[str | None, str | None]:
    """Select the session's tmux pane, then bring forward the terminal tab that's showing tmux."""
    tmux = _tmux_bin()
    if not tmux:
        return "This session runs inside tmux, but the tmux command wasn't found.", None
    pane = next((p for p in _lines([tmux, "list-panes", "-a", "-F", "#{pane_tty}\t#{session_id}\t#{window_id}\t#{pane_id}\t#{session_name}"])
                 if len(p) == 5 and p[0] == tty), None)
    if not pane or not all(TMUX_ID.match(x) for x in pane[1:4]):
        return "Couldn't find this session's pane in tmux.", None
    _, session_id, window_id, pane_id, name = pane
    subprocess.run([tmux, "select-window", "-t", window_id], capture_output=True, timeout=10)
    subprocess.run([tmux, "select-pane", "-t", pane_id], capture_output=True, timeout=10)
    clients = [c for c in _lines([tmux, "list-clients", "-F", "#{client_tty}\t#{session_id}\t#{client_pid}\t#{client_activity}"])
               if len(c) == 4 and TTY.match(c[0]) and c[2].isdigit()]
    if not clients:
        return None, f"Selected its pane in tmux, but no terminal is showing tmux session “{name}”. Attach with: tmux attach -t {name}"
    client = next((c for c in clients if c[1] == session_id), None)
    if not client:  # no terminal shows this tmux session: switch the most recently used one to it
        client = max(clients, key=lambda c: int(c[3]) if c[3].isdigit() else 0)
        subprocess.run([tmux, "switch-client", "-c", client[0], "-t", session_id], capture_output=True, timeout=10)
    table = process_table()
    # The client process is itself called tmux, so look for its app from its parent (the shell or terminal).
    host = host_of(table.get(int(client[2]), (0, "", ""))[0], table)
    if host.get("kind") in ("", "tmux"):
        return None, "Selected its pane in tmux, but couldn't tell which app is showing tmux."
    error, note = focus({"kind": "interactive", "host": host, "tty": client[0], "pid": int(client[2])})
    return error, note


def _attached(session_id: str) -> tuple[int, str] | None:
    """A `claude attach <id>` that's already running in some terminal: (pid, tty)."""
    try:
        out = subprocess.run(["ps", "-axo", "pid=,tty=,args="], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[0].isdigit() and parts[1] not in ("??", "-"):
            words = parts[2].split()
            if "attach" in words and session_id in words and any(os.path.basename(w) == "claude" for w in words[:2]):
                return int(parts[0]), f"/dev/{parts[1]}"
    return None


ATTACH_TERMINAL = ('on run argv\ntell application "Terminal"\nactivate\n'
                   'do script "claude attach " & item 1 of argv\nend tell\nend run')
ATTACH_ITERM = ('on run argv\ntell application "iTerm2"\nactivate\nset w to (create window with default profile)\n'
                'tell current session of w to write text ("claude attach " & item 1 of argv)\nend tell\nend run')


def _attach(session: dict, prefer: str = "") -> tuple[str | None, str | None]:
    sid = str(session.get("id") or "")
    if not SESSION_ID.match(sid):
        return "This background session has an unexpected id.", None
    running = _attached(sid)
    if running:
        pid, tty = running
        host = host_of(pid, process_table())
        if TTY.match(tty) and host.get("kind"):
            error, note = focus({"kind": "interactive", "host": host, "tty": tty, "pid": pid})
            return error, note or "Switched to the window where it's already attached."
    iterm = prefer == "iterm"
    code, _, err = _osascript(ATTACH_ITERM if iterm else ATTACH_TERMINAL, sid)
    if code:
        return err or f"Couldn't open {'iTerm2' if iterm else 'Terminal'}.", None
    return None, f"Attached in a new {'iTerm2' if iterm else 'Terminal'} window."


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


FOLDER_EDITORS = ("Visual Studio Code", "Cursor", "Windsurf", "VSCodium")


def _editor(path: str, app: str, session: dict) -> tuple[str | None, str | None]:
    cwd = str(session.get("cwd") or "")
    if config.load().get("editor_opens_folder") and cwd and os.path.isdir(cwd) and any(e in path for e in FOLDER_EDITORS):
        try:  # the editor brings the window that has this folder open forward (or opens one)
            if subprocess.run(["open", "-a", path, cwd], capture_output=True, timeout=10).returncode == 0:
                return None, f"Brought {app}'s window for {session.get('project') or 'this project'} forward. The session is in its terminal panel."
        except (OSError, subprocess.SubprocessError):
            pass
    if _activate(path):
        return None, f"Brought {app} to the front. The session is in its terminal panel for {session.get('project') or 'this project'}."
    return f"Couldn't bring {app} to the front.", None


def focus(session: dict, prefer: str = "") -> tuple[str | None, str | None]:
    """Bring a session to the front. Returns (error, note); a note explains a partial jump.

    prefer is the terminal most of your sessions run in ("terminal" or "iterm"), used when a
    background session needs a new window to attach in.
    """
    if session.get("kind") == "background":
        return _attach(session, prefer)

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
    if kind == "editor" and path:
        return _editor(path, app, session)
    if kind == "claude" and _activate(path):
        return None, "Brought the Claude app to the front."
    if kind == "tmux":
        if not tty:
            return "This session runs inside tmux, but its pane couldn't be identified.", None
        return _tmux(tty)
    if path and _activate(path):
        return None, f"Brought {app} to the front."
    return "Couldn't tell which app this session is running in.", None
