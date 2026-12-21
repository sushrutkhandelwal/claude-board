"""Read the state of every Claude Code session on this machine.

Sessions come from `claude agents --json`, which lists ordinary terminal tabs,
editor terminals and background sessions. What each one last said, and whether its
turn is over, comes from its transcript under ~/.claude/projects.

    python3 sessions.py     # print a table of sessions and their states
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

import config
import hosts

PROJECTS = Path.home() / ".claude" / "projects"
JOBS = Path.home() / ".claude" / "jobs"

TAIL_BYTES = 512 * 1024
MAX_TAIL_BYTES = 8 * 1024 * 1024
DONE_FOR = 60 * 60  # a finished session counts as "done" for an hour, then "quiet"

# Tools that mean "Claude is asking you something", not "Claude wants permission".
QUESTION_TOOLS = {"AskUserQuestion", "ExitPlanMode"}

CALL_TITLE = re.compile(r"NEED YOUR CALL\s*[:—–-]\s*([^\n*]+)", re.I)
FENCE = re.compile(r"```.*?(```|$)", re.S)
REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
TAG = re.compile(r"<[^>]+>")
INJECTED = re.compile(r"<(task-notification|user-prompt-submit-hook|local-command-caveat|bash-stdout|bash-stderr|"
                      r"local-command-stdout)>")
CONTINUED = ("This session is being continued from a previous conversation", "The summarized conversation included")

_paths: dict[str, Path] = {}
_parsed: dict[str, tuple[tuple[float, int], dict]] = {}
_last_prompts: dict[str, str] = {}

# A short, user-facing note when sessions can't be listed at all (e.g. `claude` isn't installed).
problem = ""


def find_claude() -> str | None:
    """The claude command, even when started from a login item whose PATH is minimal."""
    found = shutil.which("claude")
    if found:
        return found
    home = Path.home()
    for path in (home / ".local/bin/claude", home / ".claude/local/claude", Path("/opt/homebrew/bin/claude"),
                 Path("/usr/local/bin/claude"), home / ".npm-global/bin/claude", home / ".bun/bin/claude"):
        if os.access(path, os.X_OK):
            return str(path)
    return None


def list_agents() -> list[dict]:
    global problem
    claude = find_claude()
    if not claude:
        problem = "Can't find the claude command. Install Claude Code, or make sure claude is on the PATH of the shell that started this server."
        return []
    try:
        out = subprocess.run([claude, "agents", "--json"], capture_output=True, text=True, timeout=15)
    except subprocess.TimeoutExpired:
        problem = "claude agents took too long to answer. Showing the last list until it responds."
        raise
    except (OSError, subprocess.SubprocessError) as exc:
        problem = f"Couldn't run claude agents: {exc}"
        raise
    try:
        data = json.loads(out.stdout or "[]")
    except json.JSONDecodeError:
        data = None
    if not isinstance(data, list):
        detail = (out.stderr or "").strip().splitlines()
        problem = "claude agents didn't return a session list" + (f": {detail[-1][:200]}" if detail else ".")
        raise RuntimeError(problem)
    problem = ""
    return [a for a in data if isinstance(a, dict)]


def transcript_path(session_id: str) -> Path | None:
    path = _paths.get(session_id)
    if path and path.exists():
        return path
    for path in PROJECTS.glob(f"*/{session_id}.jsonl"):
        _paths[session_id] = path
        return path
    return None


def _entries(path: Path, size: int):
    """Yield transcript entries newest first, reading more of the file only if needed."""
    want = TAIL_BYTES
    seen = 0
    while True:
        with path.open("rb") as f:
            start = max(0, size - want)
            f.seek(start)
            data = f.read(size - start)
        lines = data.split(b"\n")
        if start > 0:
            lines = lines[1:]  # first line is probably cut off
        lines.reverse()
        for i, line in enumerate(lines):
            if i < seen or not line.strip():
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(entry, dict):
                yield entry
        seen = len(lines)
        if start == 0 or want >= MAX_TAIL_BYTES:
            return
        want *= 4


def _texts(content) -> list[str]:
    if isinstance(content, str):
        return [content]
    if isinstance(content, list):
        return [p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text"]
    return []


def _parts(content, kind: str) -> list[dict]:
    return [p for p in content if isinstance(p, dict) and p.get("type") == kind] if isinstance(content, list) else []


def clean_prompt(text: str) -> str | None:
    """What you typed, or None for things Claude Code injected (hook output, task results, …)."""
    text = REMINDER.sub("", text)
    name = re.search(r"<command-name>(.*?)</command-name>", text, re.S)
    if name:
        args = re.search(r"<command-args>(.*?)</command-args>", text, re.S)
        return f"{name.group(1).strip()} {args.group(1).strip() if args else ''}".strip()
    stripped = text.lstrip()
    if INJECTED.search(text) or stripped.startswith(("Caveat:", "[Request interrupted")) or stripped.startswith(CONTINUED):
        return None
    text = TAG.sub("", text).strip()
    return text or None


def plain(line: str) -> str:
    line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)
    line = re.sub(r"\*\*|__|`", "", line)
    line = re.sub(r"^\s*(#+|>)\s*", "", line)
    line = re.sub(r"^\s*([-•]|\d+\.)\s+", "", line)
    return re.sub(r"\s+", " ", line).strip()


def one_liner(text: str, limit: int = 180) -> str:
    for raw in text.splitlines():
        line = plain(raw)
        if not line or raw.strip().startswith(("⚠️", "---", "|", "```")) or set(line) <= set("-=|: "):
            continue
        if len(line) > limit:
            cut = re.search(r"^(.{40,%d}?[.!?])\s" % limit, line)
            line = cut.group(1) if cut else line[: limit - 1].rstrip() + "…"
        return line
    return ""


def _when(stamp) -> float | None:
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp() if isinstance(stamp, str) else None
    except ValueError:
        return None


def _question_text(tool: dict) -> str:
    """The question an AskUserQuestion / ExitPlanMode call is asking."""
    data = tool.get("input") if isinstance(tool.get("input"), dict) else {}
    if tool.get("name") == "ExitPlanMode":
        return "Approve the plan?"
    questions = data.get("questions")
    if isinstance(questions, list) and questions and isinstance(questions[0], dict):
        return str(questions[0].get("question") or "")[:300]
    return str(data.get("question") or "")[:300]


def read_transcript(path: Path) -> dict:
    """The facts we need from a transcript: last reply, last prompt, and whether the turn is over."""
    stat = path.stat()
    key = (stat.st_mtime, stat.st_size)
    cached = _parsed.get(str(path))
    if cached and cached[0] == key:
        return cached[1]

    last_text = None
    last_prompt = None
    turn_over = None        # decided by the newest conversation entry
    pending_tool = None     # the tool call the newest entry is waiting on, if any
    interrupted = False
    last_at = None
    for entry in _entries(path, stat.st_size):
        if entry.get("isSidechain"):
            continue  # subagent traffic
        kind = entry.get("type")
        if kind == "system":
            if entry.get("subtype") == "turn_duration" and turn_over is None:
                turn_over = True
            continue
        if kind not in ("user", "assistant"):
            continue
        message = entry.get("message") if isinstance(entry.get("message"), dict) else {}
        content = message.get("content")
        at = _when(entry.get("timestamp"))

        if kind == "assistant":
            if turn_over is None:
                tools = _parts(content, "tool_use")
                if message.get("stop_reason") in ("end_turn", "stop_sequence", "max_tokens") and not tools:
                    turn_over = True
                else:
                    turn_over = False
                    pending_tool = tools[-1] if tools else None
            if last_at is None:
                last_at = at
            if last_text is None:
                text = "\n".join(t for t in _texts(content) if t.strip())
                if text.strip():
                    last_text = text
        else:  # user
            if entry.get("isMeta") or entry.get("isCompactSummary"):
                continue
            if _parts(content, "tool_result"):
                if turn_over is None:
                    turn_over = False  # a tool just finished; Claude is carrying on
                if last_at is None:
                    last_at = at
                continue
            texts = _texts(content)
            if any(t.lstrip().startswith("[Request interrupted") for t in texts):
                if turn_over is None:
                    turn_over, interrupted = True, True
                if last_at is None:
                    last_at = at
                continue
            prompt = next((p for p in map(clean_prompt, texts) if p), None)
            if not prompt:
                continue  # injected text, local command output: not part of the turn
            if turn_over is None:
                turn_over = False  # you asked something; the reply hasn't started yet
            if last_at is None:
                last_at = at
            if last_prompt is None:
                last_prompt = prompt
        if last_text is not None and last_prompt is not None and turn_over is not None:
            break

    sid = path.stem
    if last_prompt:
        _last_prompts[sid] = last_prompt
    info = {
        "lastText": last_text or "",
        "lastPrompt": last_prompt or _last_prompts.get(sid, ""),
        "turnOver": turn_over if turn_over is not None else True,
        "pendingTool": pending_tool,
        "interrupted": interrupted,
        "updatedAt": last_at,   # None when the transcript has no conversation yet
    }
    _parsed[str(path)] = (key, info)
    return info


def job_info(agent: dict) -> dict:
    """Background sessions without a transcript: fall back to the job's own state file (best effort)."""
    info = {"lastText": "", "lastPrompt": "", "turnOver": True, "pendingTool": None, "interrupted": False,
            "updatedAt": None}
    path = JOBS / str(agent.get("id", "")) / "state.json"
    try:
        state = json.loads(path.read_text())
        info["lastText"] = str(state.get("detail") or "")
        info["needs"] = str(state.get("needs") or "")
        info["updatedAt"] = path.stat().st_mtime
    except (OSError, ValueError, AttributeError):
        pass
    return info


def decision_in(text: str, cfg: dict) -> str | None:
    """If the reply asks for your decision, its title (or "" when it has none). None otherwise."""
    if not text:
        return None
    body = FENCE.sub("", text)  # a pattern quoted in a code block isn't a real question
    call = CALL_TITLE.search(body)
    if call:
        return plain(call.group(1))
    if any(rx.search(body) for rx in cfg["decision_regexes"]):
        return ""
    if cfg["questions_are_decisions"]:
        lines = [plain(l) for l in body.strip().splitlines() if plain(l)]
        if lines and lines[-1].endswith("?") and len(lines[-1]) <= 300:
            return lines[-1]
    return None


def classify(agent: dict, info: dict, cfg: dict) -> tuple[str, str, str]:
    """(state, decision title, note). State is one of: decision, approval, working, done, quiet, failed."""
    text = info["lastText"]
    pending = info["pendingTool"] or {}
    age = time.time() - (info["updatedAt"] or 0)
    finished = "done" if info["updatedAt"] and age < DONE_FOR else "quiet"

    if agent.get("kind") == "background":
        state = agent.get("state")
        if state == "working":
            return "working", "", ""
        if state == "failed":
            return "failed", "", ""
        if state == "blocked":
            title = decision_in(text, cfg)
            if title is not None:
                return "decision", title, ""
            needs = info.get("needs", "")
            if re.search(r"\brestart\b", needs, re.I):
                return "failed", "", "Needs a restart"
            return "approval", "", ""
        title = decision_in(text, cfg)
        return ("decision", title, "") if title is not None else (finished, "", "")

    if pending.get("name") in QUESTION_TOOLS:
        return "decision", _question_text(pending), ""
    status = agent.get("status")
    if status == "waiting":
        return "approval", "", ""
    if status == "busy" and not info["turnOver"]:
        return "working", "", ""
    # Turn is over. "busy" past this point means a command it started is still running (a dev server, say).
    note = "Background task still running" if status == "busy" else ""
    if not info["turnOver"] and pending:
        note = "Stopped mid-task"  # idle with an unanswered tool call: it was interrupted or quit
    elif info["interrupted"]:
        note = "Interrupted"
    title = decision_in(text, cfg)
    if title is not None:
        return "decision", title, note
    return finished, "", note


def snapshot() -> list[dict]:
    cfg = config.load()
    tags = config.labels()
    agents = list_agents()
    table = hosts.process_table()
    sessions = []
    for agent in agents:
        sid = str(agent.get("sessionId") or "")
        path = transcript_path(sid) if sid else None
        try:
            info = read_transcript(path) if path else job_info(agent)
        except OSError:
            info = job_info(agent)
        state, decision, note = classify(agent, info, cfg)
        started = (agent.get("startedAt") or 0) / 1000
        updated = info["updatedAt"] or started
        pid = agent.get("pid") if isinstance(agent.get("pid"), int) else None
        tty = table.get(pid, (0, "", ""))[1] if pid else ""
        cwd = str(agent.get("cwd") or "")
        waiting = str(agent.get("waitingFor") or info.get("needs") or "")
        if state == "approval" and not waiting and info["pendingTool"]:
            waiting = f"Allow {info['pendingTool'].get('name', 'a tool')}?"
        sessions.append({
            "id": str(agent.get("id") or sid),
            "sessionId": sid,
            "name": str(agent.get("name") or ""),
            "kind": agent.get("kind"),
            "pid": pid,
            "tty": tty,
            "host": hosts.host_of(pid, table) if pid else {"kind": "", "app": "", "path": ""},
            "cwd": cwd,
            "project": Path(cwd).name or cwd,
            "label": tags.get(cwd) or {"color": "", "emoji": ""},
            "where": cwd.replace(str(Path.home()), "~", 1),
            "state": state,
            "note": note,
            "summary": one_liner(info["lastText"]),
            "decision": decision,
            "waitingFor": waiting,
            "lastPrompt": one_liner(info["lastPrompt"], 140),
            "lastText": info["lastText"],
            "updatedAt": updated,
            "startedAt": started,
        })
    return sessions


def focus(session: dict) -> tuple[str | None, str | None]:
    return hosts.focus(session)


if __name__ == "__main__":
    for s in snapshot():
        where = s["host"]["app"] or "?"
        detail = s["decision"] or s["waitingFor"] or s["summary"]
        print(f"{s['state']:9} {s['project'][:22]:22} {where[:10]:10} {s['note'][:24]:24} {detail}"[:200])
