"""Settings, read from ~/.config/claude-board/config.json. Every key is optional.

    {
      "port": 47411,
      "mac_notifications": true,
      "notify_replies": false,
      "notify_sound": true,
      "decision_patterns": ["NEED YOUR CALL", "^Waiting on you"],
      "questions_are_decisions": true,
      "hide_folders": ["/tmp", "/private/tmp", "/var/folders", "/private/var/folders"],
      "editor_opens_folder": false,
      "remote": false,
      "remote_devices": []
    }

decision_patterns are regular expressions matched line by line against Claude's last
message (case-insensitive). A match marks the session as waiting for your decision.

remote lets your phones and tablets open the board through Tailscale; `server.py --remote` sets it
up. remote_devices names other devices on your account that may open it too (Tailscale's names).

Also where Claude Board keeps its other files, so every module uses the same names.
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import tempfile
from pathlib import Path

NAME = "claude-board"
VERSION = "0.4.0"
MAC = platform.system() == "Darwin"
CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
CONFIG_DIR = CONFIG_HOME / NAME
PATH = CONFIG_DIR / "config.json"
CACHE_DIR = (Path.home() / "Library" / "Caches" / NAME if MAC
             else Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / NAME)
LOG = Path.home() / "Library" / "Logs" / f"{NAME}.log"
SUPPORT_DIR = Path.home() / "Library" / "Application Support" / "Claude Board"
LOGIN_LABEL = f"local.{NAME}"
OLD_NAME = "claude-sessions"  # the name before 0.2; its settings and labels are copied over once


def _migrate() -> None:
    """Copy settings and labels from the old folder name, once, so nothing is lost in the rename."""
    old = CONFIG_HOME / OLD_NAME
    if CONFIG_DIR.exists() or not old.is_dir():
        return
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        for name in ("config.json", "labels.json", "muted.json"):
            if (old / name).is_file():
                shutil.copy2(old / name, CONFIG_DIR / name)
                os.chmod(CONFIG_DIR / name, 0o600)
    except OSError:
        pass


_migrate()

DEFAULTS = {
    "port": 47411,
    "mac_notifications": True,
    # Notify when a session needs you (decision, question, approval, failure). Finished replies
    # only when this is on, so a dozen busy sessions don't bury the ones that need you.
    "notify_replies": False,
    "notify_sound": True,
    # VS Code, Cursor and the like: also pass the project folder, which brings that project's window
    # forward (and opens one if it isn't open).
    "editor_opens_folder": False,
    # A "NEED YOUR CALL" heading, or a first line starting with "Waiting on you". Both are optional
    # conventions some people put in CLAUDE.md; Claude's own questions are caught separately.
    "decision_patterns": [r"^\W{0,8}NEED YOUR CALL\b", r"^\W{0,8}Waiting on you\b"],
    # A reply whose last line is a question counts as waiting for you.
    "questions_are_decisions": True,
    # Sessions started in these folders (or below them) aren't shown: throwaway sessions that
    # scripts and tools start in temporary folders. Add your own, e.g. "~/scratch".
    "hide_folders": ["/tmp", "/private/tmp", "/var/folders", "/private/var/folders"],
    # Your own devices may open the board through `tailscale serve` (see remote.py). Off until --remote.
    "remote": False,
    # Other devices on your Tailscale account allowed to open it, besides phones and tablets.
    "remote_devices": [],
}

_cache: tuple[float, dict] | None = None


def load() -> dict:
    """The merged settings. Re-read only when the file changes; bad values fall back to defaults."""
    global _cache
    try:
        mtime = PATH.stat().st_mtime
    except OSError:
        mtime = -1.0
    if _cache and _cache[0] == mtime:
        return _cache[1]
    data = {}
    if mtime >= 0:
        try:
            data = json.loads(PATH.read_text())
        except (OSError, ValueError):
            data = {}
    cfg = dict(DEFAULTS)
    if isinstance(data, dict):
        if isinstance(data.get("port"), int) and 1024 <= data["port"] <= 65535:
            cfg["port"] = data["port"]
        for key in ("mac_notifications", "questions_are_decisions", "notify_replies", "notify_sound", "editor_opens_folder",
                    "remote"):
            if isinstance(data.get(key), bool):
                cfg[key] = data[key]
        patterns = data.get("decision_patterns")
        if isinstance(patterns, list) and all(isinstance(p, str) for p in patterns):
            cfg["decision_patterns"] = patterns
        devices = data.get("remote_devices")
        if isinstance(devices, list) and all(isinstance(d, str) for d in devices):
            cfg["remote_devices"] = devices
        folders = data.get("hide_folders")
        if isinstance(folders, list) and all(isinstance(p, str) for p in folders):
            cfg["hide_folders"] = folders
    cfg["decision_regexes"] = _compile(cfg["decision_patterns"])
    cfg["hidden_roots"] = [os.path.expanduser(p).rstrip("/") for p in cfg["hide_folders"] if p.strip("/ ")]
    _cache = (mtime, cfg)
    return cfg


def is_hidden(cwd: str, cfg: dict) -> bool:
    """True if a session started in one of the hide_folders (or a folder inside one)."""
    if not cwd:
        return False
    for path in {cwd, os.path.realpath(cwd)}:
        if any(path == root or path.startswith(root + "/") for root in cfg.get("hidden_roots", [])):
            return True
    return False


def _compile(patterns: list[str]) -> list[re.Pattern]:
    out = []
    for p in patterns:
        try:
            out.append(re.compile(p, re.I | re.M))
        except re.error:
            pass  # a broken pattern is skipped rather than taking the whole tool down
    return out


def save(updates: dict) -> dict:
    """Write changed keys back to the file (atomically, private to this user)."""
    try:
        current = json.loads(PATH.read_text()) if PATH.exists() else {}
    except (OSError, ValueError):
        current = {}
    if not isinstance(current, dict):
        current = {}
    current.update(updates)
    PATH.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=PATH.parent, prefix=".config-")
    with os.fdopen(fd, "w") as f:
        json.dump(current, f, indent=2)
        f.write("\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, PATH)
    return load()


# ---------- Muted sessions: no notifications from them until they end ----------

MUTED_PATH = PATH.with_name("muted.json")


def muted() -> set[str]:
    try:
        data = json.loads(MUTED_PATH.read_text())
    except (OSError, ValueError):
        return set()
    return {x for x in data if isinstance(x, str)} if isinstance(data, list) else set()


def set_muted(session_id: str, on: bool, keep: set[str] | None = None) -> set[str]:
    """Mute or unmute one session. Sessions that have ended (not in `keep`) are dropped from the list."""
    ids = muted()
    ids = (ids | {session_id}) if on else (ids - {session_id})
    if keep is not None:
        ids &= keep | {session_id}
    _write(MUTED_PATH, sorted(ids))
    return ids


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.stem}-")
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


# ---------- Per-project labels: a colour and/or an emoji, keyed by project folder ----------

LABELS_PATH = PATH.with_name("labels.json")
PALETTE = ("red", "orange", "yellow", "green", "teal", "blue", "indigo", "purple", "pink", "slate")
# Colours from before the palette was cut to ten, mapped to the nearest one that's left.
OLD_COLOURS = {"rose": "pink", "magenta": "purple", "cyan": "teal", "lime": "green", "brown": "orange", "sand": "yellow",
               "gray": "slate"}
_labels_cache: tuple[float, dict] | None = None


def labels() -> dict:
    """folder -> {"color": name or "", "emoji": text or ""}. Re-read only when the file changes."""
    global _labels_cache
    try:
        mtime = LABELS_PATH.stat().st_mtime
    except OSError:
        return {}
    if _labels_cache and _labels_cache[0] == mtime:
        return _labels_cache[1]
    try:
        data = json.loads(LABELS_PATH.read_text())
    except (OSError, ValueError):
        data = {}
    clean = {}
    if isinstance(data, dict):
        for key, value in data.items():
            if isinstance(key, str) and isinstance(value, dict):
                label = _clean_label(value.get("color"), value.get("emoji"))
                if label:
                    clean[key] = label
    _labels_cache = (mtime, clean)
    return clean


def _clean_label(color, emoji) -> dict | None:
    color = OLD_COLOURS.get(color, color)
    color = color if color in PALETTE else ""
    emoji = emoji if isinstance(emoji, str) else ""
    # One short symbol: no control characters, no markup, at most a few code points (flags, skin tones, ZWJ sequences).
    emoji = "".join(ch for ch in emoji.strip() if ch.isprintable() and ch not in "<>&\"'`")[:16]
    return {"color": color, "emoji": emoji} if color or emoji else None


def set_label(folder: str, color, emoji) -> dict | None:
    """Save (or clear, when both are empty) the label for one project folder."""
    current = dict(labels())
    label = _clean_label(color, emoji)
    if label:
        current[folder] = label
    else:
        current.pop(folder, None)
    LABELS_PATH.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=LABELS_PATH.parent, prefix=".labels-")
    with os.fdopen(fd, "w") as f:
        json.dump(current, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, LABELS_PATH)
    return label
