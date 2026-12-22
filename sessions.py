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

# Remote Control: a session connected to claude.ai keeps writing {"type":"bridge-session","sessionId":…,
# "bridgeSessionId":"cse_…"} into its transcript. The same id, with "session_" in place of "cse_", is its page at
# claude.ai/code, which the Claude app on a phone opens. Only whole entries of that type count, not the key
# appearing in a message or a tool's output.
BRIDGE_KEY = b'"bridgeSessionId"'
BRIDGE_ID = re.compile(r"cse_([A-Za-z0-9]{8,64})")
REMOTE_URL = "https://claude.ai/code/session_{}"
BRIDGE_CHUNK = 1024 * 1024
BRIDGE_OVERLAP = 64 * 1024        # longer than any bridge entry, so one cut by a chunk edge is read whole
BRIDGE_LOOK_BACK = 64 * 1024 * 1024  # a connected session writes one far more often; don't read gigabytes

_paths: dict[str, Path] = {}
_parsed: dict[str, tuple[tuple[float, int], dict]] = {}
_last_prompts: dict[str, str] = {}
_prompt_times: dict[str, float | None] = {}
_bridges: dict[str, tuple[int, str]] = {}  # transcript -> (bytes looked at, newest Remote Control id)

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
    detail = " ".join(((out.stderr or "").strip().splitlines() or [""])[-1:])[:200]
    if out.returncode != 0:
        if re.search(r"unknown (command|option)|unrecognized|invalid choice|did you mean", f"{out.stderr} {out.stdout}", re.I):
            problem = ("This version of Claude Code can't list sessions (it has no `claude agents`). "
                       "Run `claude update`, then restart Claude Board.")
        else:
            problem = f"`claude agents` failed (exit code {out.returncode})" + (f": {detail}" if detail else ".")
        raise RuntimeError(problem)
    try:
        data = json.loads(out.stdout or "[]")
    except json.JSONDecodeError:
        data = None
    if not isinstance(data, list):
        problem = "`claude agents --json` didn't return a session list" + (f": {detail}" if detail else ". Run `claude update`.")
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


def _newest_bridge(data: bytes, first_line_whole: bool, sid: str) -> str:
    lines = data.split(b"\n")
    if not first_line_whole:
        lines = lines[1:]
    for line in reversed(lines):
        if BRIDGE_KEY not in line:
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue  # cut off, or still being written
        if isinstance(entry, dict) and entry.get("type") == "bridge-session" and entry.get("sessionId", sid) == sid:
            found = BRIDGE_ID.fullmatch(str(entry.get("bridgeSessionId") or ""))
            if found:
                return found.group(1)
    return ""


def remote_control_id(path: Path, size: int) -> str:
    """The newest Remote Control id in a transcript, or "" if the session never connected. The first look
    reads back from the end (64 MB at most); after that, only what was added since."""
    key, sid = str(path), path.stem
    done, found = _bridges.get(key, (0, ""))
    if size < done:  # a different file now
        done, found = 0, ""
    if size == done:
        return found
    with path.open("rb") as f:
        if done:
            start = max(0, done - BRIDGE_OVERLAP)  # an entry that was still being written last time
            f.seek(start)
            found = _newest_bridge(f.read(size - start), start == 0, sid) or found
        else:
            end = size
            while end > 0 and size - end < BRIDGE_LOOK_BACK:
                start = max(0, end - BRIDGE_CHUNK)
                f.seek(start)
                found = _newest_bridge(f.read(min(size, end + BRIDGE_OVERLAP) - start), start == 0, sid)
                if found:
                    break
                end = start
    _bridges[key] = (size, found)
    return found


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


def describe_tool(tool: dict | None, summary: bool = False) -> dict | None:
    """A tool call in a few words, for the card: {"verb": "run", "detail": "npm test", "code": True}.

    With summary=True (what a working session is doing), a command's own description is used
    when it has one; for approvals the command itself is shown, since that's what you allow.
    """
    if not tool or not isinstance(tool, dict):
        return None
    name = str(tool.get("name") or "")
    data = tool.get("input") if isinstance(tool.get("input"), dict) else {}
    base = lambda p: os.path.basename(str(p or "").rstrip("/")) or str(p or "")
    if name == "Bash":
        if summary and str(data.get("description") or "").strip():
            return {"verb": "", "detail": " ".join(str(data["description"]).split())[:160], "code": False}
        command = str(data.get("command") or "").strip()
        first = command.splitlines()[0] if command else ""
        more = " …" if "\n" in command else ""
        return {"verb": "run", "detail": " ".join(first.split())[:300] + more, "code": True}
    if name in ("Edit", "MultiEdit", "NotebookEdit"):
        return {"verb": "edit", "detail": base(data.get("file_path") or data.get("notebook_path")), "code": True}
    if name == "Write":
        return {"verb": "write", "detail": base(data.get("file_path")), "code": True}
    if name == "Read":
        return {"verb": "read", "detail": base(data.get("file_path")), "code": True}
    if name in ("Grep", "Glob"):
        return {"verb": "search for", "detail": str(data.get("pattern") or "")[:120], "code": True}
    if name == "WebFetch":
        host = re.sub(r"^https?://([^/]+).*$", r"\1", str(data.get("url") or ""))
        return {"verb": "fetch", "detail": host[:120], "code": True}
    if name == "WebSearch":
        return {"verb": "search the web for", "detail": str(data.get("query") or "")[:160], "code": False}
    if name in ("Task", "Agent"):
        return {"verb": "run a subagent", "detail": str(data.get("description") or "")[:160], "code": False}
    if name.startswith("mcp__"):
        parts = name.split("__")
        return {"verb": "use", "detail": f"{parts[1]}: {parts[-1]}" if len(parts) > 2 else name, "code": False}
    return {"verb": "use", "detail": name, "code": False} if name else None


def question_details(tool: dict | None) -> dict | None:
    """What Claude's question tool or plan approval is asking, for the card: the questions with their
    options, or the first lines of the plan."""
    if not tool or tool.get("name") not in QUESTION_TOOLS:
        return None
    data = tool.get("input") if isinstance(tool.get("input"), dict) else {}
    if tool.get("name") == "ExitPlanMode":
        lines = [plain(l) for l in str(data.get("plan") or "").splitlines()]
        lines = [l for l in lines if l and not set(l) <= set("-=|: ")]
        return {"kind": "plan", "plan": lines[:2], "items": []}
    raw = data.get("questions")
    if not isinstance(raw, list):
        raw = [data] if data.get("question") else []
    items = []
    for q in raw[:4]:
        if not isinstance(q, dict) or not str(q.get("question") or "").strip():
            continue
        options = []
        for o in q.get("options") if isinstance(q.get("options"), list) else []:
            if isinstance(o, dict) and str(o.get("label") or "").strip():
                options.append({"label": str(o["label"])[:120], "description": str(o.get("description") or "")[:300]})
            elif isinstance(o, str) and o.strip():
                options.append({"label": o[:120], "description": ""})
        items.append({"q": str(q["question"])[:300], "header": str(q.get("header") or "")[:40],
                      "multi": bool(q.get("multiSelect")), "options": options[:6]})
    return {"kind": "ask", "items": items} if items else None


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
    last_tool = None        # the newest tool call of the current turn (what it's doing, or just did)
    prompt_at = None        # when you sent the prompt the current turn answers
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
            if last_tool is None and last_prompt is None:
                calls = _parts(content, "tool_use")
                last_tool = calls[-1] if calls else None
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
                last_prompt, prompt_at = prompt, at
        if last_text is not None and last_prompt is not None and turn_over is not None:
            break

    try:
        remote_id = remote_control_id(path, stat.st_size)
    except OSError:
        remote_id = ""
    sid = path.stem
    if last_prompt:
        _last_prompts[sid] = last_prompt
        _prompt_times[sid] = prompt_at
    info = {
        "lastText": last_text or "",
        "lastPrompt": last_prompt or _last_prompts.get(sid, ""),
        "turnOver": turn_over if turn_over is not None else True,
        "pendingTool": pending_tool,
        "interrupted": interrupted,
        "updatedAt": last_at,   # None when the transcript has no conversation yet
        "lastTool": last_tool,
        # A long turn can push its prompt out of the part we read; the time seen on an earlier scan still holds.
        "promptAt": prompt_at if last_prompt else _prompt_times.get(sid),
        "remoteId": remote_id,
    }
    _parsed[str(path)] = (key, info)
    return info


def job_info(agent: dict) -> dict:
    """Background sessions without a transcript: fall back to the job's own state file (best effort)."""
    info = {"lastText": "", "lastPrompt": "", "turnOver": True, "pendingTool": None, "interrupted": False,
            "updatedAt": None, "lastTool": None, "promptAt": None, "remoteId": ""}
    path = JOBS / str(agent.get("id", "")) / "state.json"
    try:
        state = json.loads(path.read_text())
        info["lastText"] = str(state.get("detail") or "")
        info["needs"] = str(state.get("needs") or "")
        info["updatedAt"] = path.stat().st_mtime
    except (OSError, ValueError, AttributeError):
        pass
    return info


def asks(text: str, cfg: dict) -> tuple[str, str] | None:
    """Whether the reply asks you something: (title, how), or None.

    how is "call" for a NEED YOUR CALL block, "pattern" for one of your decision patterns,
    and "question" for a reply that simply ends with a question.
    """
    if not text:
        return None
    body = FENCE.sub("", text)  # a pattern quoted in a code block isn't a real question
    call = CALL_TITLE.search(body)
    if call:
        return plain(call.group(1)), "call"
    if any(rx.search(body) for rx in cfg["decision_regexes"]):
        return "", "pattern"
    if cfg["questions_are_decisions"]:
        lines = [plain(l) for l in body.strip().splitlines() if plain(l)]
        if lines and lines[-1].endswith("?") and len(lines[-1]) <= 300:
            return lines[-1], "question"
    return None


def decision_in(text: str, cfg: dict) -> str | None:
    """If the reply asks for your decision, its title (or "" when it has none). None otherwise."""
    found = asks(text, cfg)
    return found[0] if found else None


def _asked(text: str, cfg: dict) -> tuple[str, str] | None:
    """(state, title) when the reply asks you something: "question" for a reply that just ends
    with a question, "decision" for a real choice."""
    found = asks(text, cfg)
    if not found:
        return None
    return ("question" if found[1] == "question" else "decision"), found[0]


def classify(agent: dict, info: dict, cfg: dict) -> tuple[str, str, str]:
    """(state, title, note). State is one of: decision, question, approval, working, done, quiet, failed."""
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
            asked = _asked(text, cfg)
            if asked:
                return asked[0], asked[1], ""
            needs = info.get("needs", "")
            if re.search(r"\brestart\b", needs, re.I):
                return "failed", "", "Needs a restart"
            return "approval", "", ""
        asked = _asked(text, cfg)
        return (asked[0], asked[1], "") if asked else (finished, "", "")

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
    asked = _asked(text, cfg)
    if asked:
        return asked[0], asked[1], note
    return finished, "", note


hidden = 0  # sessions left out by the last snapshot because of hide_folders


def snapshot() -> list[dict]:
    global hidden
    cfg = config.load()
    tags = config.labels()
    quiet = config.muted()
    agents = list_agents()
    table = hosts.process_table()
    sessions = []
    skipped = 0
    for agent in agents:
        if config.is_hidden(str(agent.get("cwd") or ""), cfg):
            skipped += 1
            continue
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
        wants = describe_tool(info["pendingTool"]) if state == "approval" else None
        if wants or waiting.strip().lower() in ("permission prompt", "permission"):
            # Claude Code only says "permission prompt"; the transcript says what for.
            waiting = f"Wants to {wants['verb']} {wants['detail']}".strip() if wants else "Waiting for your permission"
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
            "muted": bool(sid and sid in quiet),
            "where": cwd.replace(str(Path.home()), "~", 1),
            "state": state,
            "note": note,
            "summary": one_liner(info["lastText"]),
            "decision": decision,
            "question": question_details(info["pendingTool"]) if state == "decision" else None,
            "wants": wants,
            # While it works: what it's doing now (or last did), and since when.
            "activity": dict(describe_tool(info.get("pendingTool") or info.get("lastTool"), summary=True) or {},
                             now=bool(info.get("pendingTool"))) if state == "working" and (info.get("pendingTool") or info.get("lastTool")) else None,
            "turnStartedAt": info.get("promptAt") if state == "working" else None,
            "waitingFor": waiting,
            "lastPrompt": one_liner(info["lastPrompt"], 140),
            "lastText": info["lastText"],
            # The session's page in the Claude app (phone, web, desktop) while Remote Control is on for it.
            "remoteUrl": REMOTE_URL.format(info["remoteId"]) if info.get("remoteId") else "",
            "updatedAt": updated,
            "startedAt": started,
        })
    hidden = skipped
    return sessions


def focus(session: dict, prefer: str = "") -> tuple[str | None, str | None]:
    return hosts.focus(session, prefer)


if __name__ == "__main__":
    for s in snapshot():
        where = s["host"]["app"] or "?"
        detail = s["decision"] or s["waitingFor"] or s["summary"]
        print(f"{s['state']:9} {s['project'][:22]:22} {where[:10]:10} {s['note'][:24]:24} {detail}"[:200])
