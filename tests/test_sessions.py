"""Status detection against small, hand-made transcripts.

    python3 -m unittest discover -s tests
"""

import json
import sys
import tempfile
import time
import unittest
from unittest import mock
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

    def test_trailing_question_is_a_question_not_a_decision(self):
        state, title, _ = self.state(user("go"), said("I've drafted it.\n\nShould I open the PR now?"))
        self.assertEqual((state, title), ("question", "Should I open the PR now?"))

    def test_questions_can_be_switched_off(self):
        cfg = dict(CFG, questions_are_decisions=False)
        info = self.info(user("go"), said("Should I open the PR now?"))
        self.assertEqual(sessions.classify({"kind": "interactive", "status": "idle"}, info, cfg)[0], "done")

    def test_ask_user_question_tool(self):
        state, title, _ = self.state(user("plan it"), calls("AskUserQuestion", questions=[{"question": "Which database?"}]),
                                     status="busy")
        self.assertEqual((state, title), ("decision", "Which database?"))

    def test_question_tool_options_reach_the_card(self):
        tool = {"name": "AskUserQuestion", "input": {"questions": [
            {"question": "Which database?", "header": "Database", "multiSelect": False,
             "options": [{"label": "Postgres", "description": "What the rest of the app uses."},
                         {"label": "SQLite", "description": "Simpler, single file.", "preview": "x"}]},
            {"question": "Add an index?", "options": ["Yes", "No"]}]}}
        q = sessions.question_details(tool)
        self.assertEqual(q["kind"], "ask")
        self.assertEqual([o["label"] for o in q["items"][0]["options"]], ["Postgres", "SQLite"])
        self.assertEqual(q["items"][0]["options"][0]["description"], "What the rest of the app uses.")
        self.assertEqual([o["label"] for o in q["items"][1]["options"]], ["Yes", "No"])

    def test_plan_approval_shows_the_plan(self):
        tool = {"name": "ExitPlanMode", "input": {"plan": "# Plan\n\n1. **Add** the table\n2. Backfill it\n3. Switch reads"}}
        q = sessions.question_details(tool)
        self.assertEqual((q["kind"], q["plan"]), ("plan", ["Plan", "Add the table"]))
        self.assertIsNone(sessions.question_details({"name": "Bash", "input": {"command": "ls"}}))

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


class HiddenFolders(unittest.TestCase):
    def test_temporary_folders_are_hidden_by_default(self):
        cfg = dict(CFG, hidden_roots=[p.rstrip("/") for p in config.DEFAULTS["hide_folders"]])
        self.assertTrue(config.is_hidden("/private/tmp/claude-501/x/approval-test", cfg))
        self.assertTrue(config.is_hidden("/var/folders/ab/T/run", cfg))
        self.assertFalse(config.is_hidden("/Users/alex/code/tmpl", cfg))
        self.assertFalse(config.is_hidden("/tmpfoo", cfg))
        self.assertFalse(config.is_hidden("", cfg))

    def test_hidden_sessions_are_counted_not_shown(self):
        agents = [{"pid": 1, "cwd": "/private/tmp/x", "kind": "interactive", "status": "idle", "sessionId": "abcd1"},
                  {"pid": 2, "cwd": "/Users/alex/code/app", "kind": "interactive", "status": "idle", "sessionId": "abcd2"}]
        cfg = dict(CFG, hidden_roots=["/tmp", "/private/tmp"])
        with mock.patch.object(sessions, "list_agents", return_value=agents), \
             mock.patch.object(sessions, "transcript_path", return_value=None), \
             mock.patch.object(hosts, "process_table", return_value={}), \
             mock.patch.object(config, "labels", return_value={}), \
             mock.patch.object(config, "load", return_value=cfg):
            shown = sessions.snapshot()
        self.assertEqual([s["cwd"] for s in shown], ["/Users/alex/code/app"])
        self.assertEqual(sessions.hidden, 1)


class PermissionPrompt(unittest.TestCase):
    """Recorded from a real session (Claude Code 2.1.354) sitting at a permission prompt."""

    def test_card_says_what_claude_wants_to_do(self):
        agents = json.loads((Path(__file__).parent / "fixtures" / "agents-permission-prompt.json").read_text())
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / f"{agents[0]['sessionId']}.jsonl"
            path.write_text("\n".join(json.dumps(e) for e in [
                user("Run curl -sI https://example.com"), calls("Bash", command="curl -sI https://example.com")]) + "\n")
            sessions._parsed.clear()
            with mock.patch.object(sessions, "list_agents", return_value=agents), \
                 mock.patch.object(sessions, "transcript_path", return_value=path), \
                 mock.patch.object(hosts, "process_table", return_value={}), \
                 mock.patch.object(config, "labels", return_value={}), \
                 mock.patch.object(config, "load", return_value=CFG):
                s = sessions.snapshot()[0]
        self.assertEqual(s["state"], "approval")
        self.assertEqual(s["wants"], {"verb": "run", "detail": "curl -sI https://example.com", "code": True})
        self.assertEqual(s["waitingFor"], "Wants to run curl -sI https://example.com")


class ListingSessions(unittest.TestCase):
    """When `claude agents` fails, the board must say so rather than show an empty board."""

    def run_with(self, code, out="", err=""):
        done = __import__("subprocess").CompletedProcess([], code, out, err)
        with mock.patch.object(sessions, "find_claude", return_value="/x/claude"), \
             mock.patch.object(sessions.subprocess, "run", return_value=done):
            return sessions.list_agents()

    def test_old_claude_code(self):
        with self.assertRaises(RuntimeError):
            self.run_with(1, err="error: unknown command 'agents'")
        self.assertIn("claude update", sessions.problem)

    def test_failure_with_no_output_is_not_an_empty_board(self):
        with self.assertRaises(RuntimeError):
            self.run_with(2)
        self.assertIn("exit code 2", sessions.problem)

    def test_not_a_list(self):
        with self.assertRaises(RuntimeError):
            self.run_with(0, out="Welcome to Claude Code")

    def test_ok(self):
        self.assertEqual(self.run_with(0, out='[{"pid": 1}]'), [{"pid": 1}])
        self.assertEqual(sessions.problem, "")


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
        lines = hosts.switch_target("proj — ◐ Fix the bug — claude — 80×24", "n1").splitlines()
        self.assertEqual(lines[1:], ["proj — ", "Fix the bug", "n1"])


class OpenTerminalTab(unittest.TestCase):
    """What the page is told after the helper runs. Nothing here touches the real Terminal."""

    def focus_with(self, outcome, detail=""):
        with mock.patch.object(hosts, "_osascript", return_value=(0, "ok:proj — Fix the bug", "")), \
             mock.patch.object(hosts, "SWITCHER", mock.Mock(exists=mock.Mock(return_value=True))), \
             mock.patch.object(hosts, "_write_target"), \
             mock.patch.object(hosts.subprocess, "run"), \
             mock.patch.object(hosts, "read_result", return_value=(outcome, detail)):
            return hosts.focus({"kind": "interactive", "host": {"kind": "terminal"}, "tty": "/dev/ttys003"})

    def test_clicked(self):
        self.assertEqual(self.focus_with("clicked", "proj — Fix the bug"), (None, None))

    def test_ambiguous_says_so(self):
        error, note = self.focus_with("ambiguous")
        self.assertIsNone(error)
        self.assertIn("same title", note)

    def test_not_allowed_is_an_error_with_the_fix(self):
        error, _ = self.focus_with("denied", "not allowed assistive access")
        self.assertIn("Accessibility", error)

    def test_no_answer(self):
        self.assertIn("didn't answer", self.focus_with("timeout")[1])

    def test_result_must_match_the_request(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(hosts, "RESULT", Path(d) / "result"):
            (Path(d) / "result").write_text("other\nclicked\nx\n")
            self.assertEqual(hosts.read_result("mine", wait=0.3), ("timeout", ""))
            (Path(d) / "result").write_text("mine\nnotfound\n\n")
            self.assertEqual(hosts.read_result("mine", wait=0.3), ("notfound", ""))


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


class Tmux(unittest.TestCase):
    """tmux: select the pane, then the terminal tab showing tmux. tmux itself is simulated."""
    TABLE = {10: (1, "", "/System/Applications/Utilities/Terminal.app/Contents/MacOS/Terminal"),
             11: (10, "/dev/ttys009", "-zsh"), 12: (11, "/dev/ttys009", "tmux")}

    def run_focus(self, clients):
        panes = [["/dev/ttys020", "$1", "@3", "%7", "work"], ["/dev/ttys021", "$1", "@3", "%8", "work"]]
        calls = []
        def lines(cmd):
            return panes if "list-panes" in cmd else clients
        with mock.patch.object(hosts, "_tmux_bin", return_value="/x/tmux"), \
             mock.patch.object(hosts, "_lines", side_effect=lines), \
             mock.patch.object(hosts.subprocess, "run", side_effect=lambda cmd, **k: calls.append(cmd)), \
             mock.patch.object(hosts, "process_table", return_value=self.TABLE), \
             mock.patch.object(hosts, "_terminal", return_value=(None, None)) as terminal:
            result = hosts.focus({"kind": "interactive", "host": {"kind": "tmux"}, "tty": "/dev/ttys021"})
        return result, calls, terminal

    def test_selects_the_pane_and_the_tab_showing_it(self):
        result, calls, terminal = self.run_focus([["/dev/ttys009", "$1", "12", "100"]])
        self.assertEqual(result, (None, None))
        self.assertIn(["/x/tmux", "select-pane", "-t", "%8"], calls)
        self.assertIn(["/x/tmux", "select-window", "-t", "@3"], calls)
        terminal.assert_called_once_with("/dev/ttys009")

    def test_switches_a_terminal_over_when_none_shows_the_session(self):
        result, calls, terminal = self.run_focus([["/dev/ttys009", "$2", "12", "100"]])
        self.assertIn(["/x/tmux", "switch-client", "-c", "/dev/ttys009", "-t", "$1"], calls)
        terminal.assert_called_once_with("/dev/ttys009")

    def test_detached_session_says_how_to_attach(self):
        (error, note), _, terminal = self.run_focus([])
        self.assertIsNone(error)
        self.assertIn("tmux attach -t work", note)
        terminal.assert_not_called()


class Attach(unittest.TestCase):
    def test_switches_to_an_existing_attach(self):
        ps = "  501 ttys004  /Users/a/.local/bin/claude attach bg-1234\n  502 ??  /usr/bin/other\n"
        table = {10: (1, "", "/Applications/iTerm.app/Contents/MacOS/iTerm2"), 501: (10, "/dev/ttys004", "claude")}
        with mock.patch.object(hosts.subprocess, "run", return_value=mock.Mock(stdout=ps)), \
             mock.patch.object(hosts, "process_table", return_value=table), \
             mock.patch.object(hosts, "_iterm", return_value=(None, None)) as iterm, \
             mock.patch.object(hosts, "_osascript") as osa:
            error, note = hosts.focus({"kind": "background", "id": "bg-1234"})
        iterm.assert_called_once_with("/dev/ttys004")
        osa.assert_not_called()
        self.assertIn("already attached", note)

    def test_new_window_in_the_terminal_you_use(self):
        with mock.patch.object(hosts, "_attached", return_value=None), \
             mock.patch.object(hosts, "_osascript", return_value=(0, "", "")) as osa:
            _, note = hosts.focus({"kind": "background", "id": "bg-1234"}, prefer="iterm")
        self.assertIs(osa.call_args[0][0], hosts.ATTACH_ITERM)
        self.assertEqual(osa.call_args[0][1], "bg-1234")
        self.assertIn("iTerm2", note)

    def test_odd_ids_never_reach_applescript(self):
        with mock.patch.object(hosts, "_osascript") as osa:
            error, _ = hosts.focus({"kind": "background", "id": "x\"; do shell script \"rm"})
        self.assertIsNotNone(error)
        osa.assert_not_called()


class Activity(unittest.TestCase):
    def test_working_card_uses_the_command_description(self):
        tool = {"name": "Bash", "input": {"command": "npm test -- --watch=false\necho done", "description": "Run the tests"}}
        self.assertEqual(sessions.describe_tool(tool, summary=True)["detail"], "Run the tests")
        self.assertEqual(sessions.describe_tool(tool)["detail"], "npm test -- --watch=false …")

    def test_turn_start_and_current_step(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "s9.jsonl"
            path.write_text("\n".join(json.dumps(e) for e in [
                user("old"), said("old answer"), user("fix the tests"), calls("Edit", file_path="/a/b/convert.ts"), tool_result()]) + "\n")
            sessions._parsed.clear()
            info = sessions.read_transcript(path)
        self.assertEqual(info["lastTool"]["name"], "Edit")
        self.assertIsNone(info["pendingTool"])
        self.assertIsNotNone(info["promptAt"])
