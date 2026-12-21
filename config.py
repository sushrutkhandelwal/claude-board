"""Settings, read from ~/.config/claude-sessions/config.json. Every key is optional.

    {
      "port": 47411,
      "mac_notifications": true,
      "decision_patterns": ["NEED YOUR CALL", "^Waiting on you"],
      "questions_are_decisions": true
    }

decision_patterns are regular expressions matched line by line against Claude's last
message (case-insensitive). A match marks the session as waiting for your decision.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

PATH = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "claude-sessions" / "config.json"

DEFAULTS = {
    "port": 47411,
    "mac_notifications": True,
    # A "NEED YOUR CALL" heading, or a first line starting with "Waiting on you". Both are optional
    # conventions some people put in CLAUDE.md; Claude's own questions are caught separately.
    "decision_patterns": [r"^\W{0,8}NEED YOUR CALL\b", r"^\W{0,8}Waiting on you\b"],
    # A reply whose last line is a question counts as waiting for you.
    "questions_are_decisions": True,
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
        for key in ("mac_notifications", "questions_are_decisions"):
            if isinstance(data.get(key), bool):
                cfg[key] = data[key]
        patterns = data.get("decision_patterns")
        if isinstance(patterns, list) and all(isinstance(p, str) for p in patterns):
            cfg["decision_patterns"] = patterns
    cfg["decision_regexes"] = _compile(cfg["decision_patterns"])
    _cache = (mtime, cfg)
    return cfg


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


# ---------- Per-project labels: a colour and/or an emoji, keyed by project folder ----------

LABELS_PATH = PATH.with_name("labels.json")
PALETTE = ("red", "rose", "pink", "magenta", "purple", "indigo", "blue", "cyan", "teal", "green", "lime",
           "yellow", "orange", "brown", "sand", "slate", "gray")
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
