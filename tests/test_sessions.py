"""Status detection against small, hand-made transcripts.

    python3 -m unittest discover -s tests
"""

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
import hosts  # noqa: E402
import sessions  # noqa: E402

NOW = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
CFG = dict(config.DEFAULTS, decision_regexes=config._compile(config.DEFAULTS["decision_patterns"]))


def user(text, **extra):
    return {"type": "user", "timestamp": NOW, "message": {"role": "user", "content": text}, **extra}


def tool_result():
    return {"type": "user", "timestamp": NOW, "message": {"role": "user", "content": [{"type": "tool_result", "content": "ok"}]}}


def said(text, stop="end_turn"):
    return {"type": "assistant", "timestamp": NOW,
            "message": {"role": "assistant", "stop_reason": stop, "content": [{"type": "text", "text": text}]}}


def calls(name, **inp):
    return {"type": "assistant", "timestamp": NOW,
            "message": {"role": "assistant", "stop_reason": "tool_use",
                        "content": [{"type": "tool_use", "name": name, "input": inp}]}}


def turn_end():
    return {"type": "system", "subtype": "turn_duration", "timestamp": NOW}


class Transcripts(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        sessions._parsed.clear()

    def tearDown(self):
        self.dir.cleanup()

    def info(self, *entries, name="s1"):
        path = Path(self.dir.name) / f"{name}.jsonl"
        path.write_text("\n".join(json.dumps(e) for e in entries) + "\n")
        return sessions.read_transcript(path)

    def state(self, *entries, status="idle", kind="interactive"):
        return sessions.classify({"kind": kind, "status": status}, self.info(*entries), CFG)

    # 1. A finished turn is finished even while a server it started keeps the session "busy".
    def test_busy_with_background_server_is_not_working(self):
        state, _, note = self.state(user("start the dev server"), calls("Bash", command="npm run dev &"),
                                    tool_result(), said("It's running on port 3000."), turn_end(), status="busy")
        self.assertEqual(state, "done")
        self.assertEqual(note, "Background task still running")

    def test_busy_mid_turn_is_working(self):
        state, _, _ = self.state(user("fix it"), calls("Bash", command="pytest"), status="busy")
        self.assertEqual(state, "working")

    # 2. Decisions are found with or without the flag line, and inside code blocks they don't count.
    def test_call_block_without_flag_line(self):
        state, title, _ = self.state(user("go"), said("Done.\n\n---\n**⚠️ NEED YOUR CALL: Ship it tonight?**\n\nOptions…"))
        self.assertEqual((state, title), ("decision", "Ship it tonight?"))

    def test_flag_line_alone(self):
        state, _, _ = self.state(user("go"), said("⚠️ **Waiting on you — 1 decision, at the bottom.**\n\nDetails."))
        self.assertEqual(state, "decision")

    def test_pattern_in_code_block_is_ignored(self):
        text = "Here is the template:\n```\n**⚠️ NEED YOUR CALL: example**\n```\nAll set."
        state, _, _ = self.state(user("show me"), said(text))
        self.assertEqual(state, "done")

    def test_trailing_question_is_a_decision(self):
        state, title, _ = self.state(user("go"), said("I've drafted it.\n\nShould I open the PR now?"))
        self.assertEqual((state, title), ("decision", "Should I open the PR now?"))

    def test_questions_can_be_switched_off(self):
        cfg = dict(CFG, questions_are_decisions=False)
        info = self.info(user("go"), said("Should I open the PR now?"))
        self.assertEqual(sessions.classify({"kind": "interactive", "status": "idle"}, info, cfg)[0], "done")

    def test_ask_user_question_tool(self):
        state, title, _ = self.state(user("plan it"), calls("AskUserQuestion", questions=[{"question": "Which database?"}]),
                                     status="busy")
        self.assertEqual((state, title), ("decision", "Which database?"))

    # Approval, interruption, and sessions with nothing in them.
    def test_waiting_status_is_approval(self):
        self.assertEqual(self.state(user("rm it"), calls("Bash", command="rm -rf build"), status="waiting")[0], "approval")

    def test_idle_with_unanswered_tool_is_stopped_not_approval(self):
        state, _, note = self.state(user("build"), calls("Bash", command="make"), status="idle")
        self.assertNotEqual(state, "approval")
        self.assertEqual(note, "Stopped mid-task")

    def test_interrupted(self):
        _, _, note = self.state(user("do x"), calls("Bash", command="x"), user("[Request interrupted by user]"))
        self.assertEqual(note, "Interrupted")

    def test_empty_transcript_has_no_time(self):
        info = self.info({"type": "system", "subtype": "informational", "timestamp": NOW})
        self.assertIsNone(info["updatedAt"])
        self.assertEqual(info["lastText"], "")

    # The "You:" line skips what Claude Code injected.
    def test_last_prompt_skips_injected_text(self):
        info = self.info(user("real question"), said("answer"),
                         user("<task-notification><task-id>bbg0ku9f3</task-id></task-notification>"), said("noted"))
        self.assertEqual(info["lastPrompt"], "real question")

    def test_subagent_lines_are_ignored(self):
        info = self.info(user("go"), said("Main answer."), {**said("Subagent chatter"), "isSidechain": True})
        self.assertEqual(info["lastText"], "Main answer.")

    def test_old_finished_turn_is_quiet(self):
        old = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - 3 * 3600))
        entry = said("Done.")
        entry["timestamp"] = old
        self.assertEqual(self.state(user("go"), entry)[0], "quiet")

    # Background jobs.
    def test_background_needing_restart_is_failed(self):
        info = {"lastText": "session policy stale", "needs": "restart this session", "turnOver": True,
                "pendingTool": None, "interrupted": False, "updatedAt": time.time()}
        state, _, note = sessions.classify({"kind": "background", "state": "blocked"}, info, CFG)
        self.assertEqual((state, note), ("failed", "Needs a restart"))


class Hosts(unittest.TestCase):
    TABLE = {
        10: (1, "", "/Applications/Utilities/Terminal.app/Contents/MacOS/Terminal"),
        11: (10, "/dev/ttys001", "-zsh"),
        12: (11, "/dev/ttys001", "claude"),
        20: (1, "", "/Applications/Visual Studio Code.app/Contents/MacOS/Electron"),
        21: (20, "", "/Applications/Visual Studio Code.app/Contents/Frameworks/Code Helper.app/Contents/MacOS/Code Helper"),
        22: (21, "/dev/ttys002", "claude"),
        30: (1, "", "/Applications/Claude.app/Contents/MacOS/Claude"),
        31: (30, "", "/Users/x/Library/Application Support/Claude/claude-code/a/claude.app/Contents/MacOS/claude"),
        40: (1, "/dev/ttys004", "tmux"),
        41: (40, "/dev/ttys005", "claude"),
    }

    def test_terminal(self):
        self.assertEqual(hosts.host_of(12, self.TABLE)["kind"], "terminal")

    def test_vscode_uses_the_outer_app(self):
        h = hosts.host_of(22, self.TABLE)
        self.assertEqual((h["kind"], h["app"], h["path"]), ("editor", "VS Code", "/Applications/Visual Studio Code.app"))

    def test_claude_desktop_skips_the_bundled_cli(self):
        self.assertEqual(hosts.host_of(31, self.TABLE)["kind"], "claude")

    def test_tmux(self):
        self.assertEqual(hosts.host_of(41, self.TABLE)["kind"], "tmux")

    def test_unknown_pid(self):
        self.assertEqual(hosts.host_of(999, self.TABLE)["kind"], "")

    def test_switch_target_drops_spinner(self):
        lines = hosts.switch_target("proj — ◐ Fix the bug — claude — 80×24").splitlines()
        self.assertEqual(lines[1:], ["proj — ", "Fix the bug"])


class Labels(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.saved = config.LABELS_PATH, config._labels_cache
        config.LABELS_PATH, config._labels_cache = Path(self.dir.name) / "labels.json", None

    def tearDown(self):
        config.LABELS_PATH, config._labels_cache = self.saved
        self.dir.cleanup()

    def test_set_read_and_clear(self):
        self.assertEqual(config.set_label("/p", "blue", " 🚀 "), {"color": "blue", "emoji": "🚀"})
        self.assertEqual(config.labels()["/p"], {"color": "blue", "emoji": "🚀"})
        config.set_label("/p", "", "")
        self.assertNotIn("/p", config.labels())

    def test_rejects_unknown_colours_and_markup(self):
        self.assertEqual(config.set_label("/p", "neon", "<img src=x>"), {"color": "", "emoji": "img src=x"[:16]})
        self.assertIsNone(config.set_label("/q", "neon", "\u0000\n"))


if __name__ == "__main__":
    unittest.main()
