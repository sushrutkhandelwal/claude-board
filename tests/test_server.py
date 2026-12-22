"""The local server: who may talk to it, and when it sends notifications.

    python3 -m unittest discover -s tests

Runs a real server on a free port with a fake list of sessions. Nothing here switches a
Terminal tab, opens System Settings or sends a notification: those calls are replaced.
"""

import http.client
import json
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
import server  # noqa: E402

CFG = dict(config.DEFAULTS, decision_regexes=[], hidden_roots=[])
SESSION = {"id": "abcd1234", "sessionId": "abcd1234", "pid": 7, "name": "", "project": "app", "cwd": "/Users/alex/app",
           "state": "done", "updatedAt": 100.0, "decision": "", "waitingFor": "", "summary": "Done.",
           "label": {"color": "", "emoji": ""}, "muted": False}


class Requests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), None)
        cls.port = cls.httpd.server_address[1]
        cls.board = server.Board(cls.port)
        cls.board.data, cls.board.scanned_at = [dict(SESSION)], 1.0
        cls.httpd.RequestHandlerClass = server.make_handler(cls.board, cls.port)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def ask(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        h = {"Host": f"127.0.0.1:{self.port}"}
        h.update(headers or {})
        conn.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
        r = conn.getresponse()
        data = r.read()
        conn.close()
        return r.status, data, dict(r.getheaders())

    def post(self, path, body, **headers):
        h = {"Origin": f"http://127.0.0.1:{self.port}", "Content-Type": "application/json"}
        h.update(headers)
        return self.ask("POST", path, body, h)

    def test_page_and_data_for_this_machine(self):
        status, _, headers = self.ask("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        status, data, _ = self.ask("GET", "/api/sessions")
        self.assertEqual(json.loads(data)["sessions"][0]["id"], "abcd1234")

    def test_other_host_names_are_refused(self):
        # DNS rebinding: a website that points its own name at 127.0.0.1 must get nothing.
        status, _, _ = self.ask("GET", "/api/sessions", headers={"Host": "evil.example:80"})
        self.assertEqual(status, 403)

    def test_localhost_is_sent_to_one_address(self):
        status, _, headers = self.ask("GET", "/", headers={"Host": f"localhost:{self.port}"})
        self.assertEqual(status, 302)
        self.assertEqual(headers["Location"], f"http://127.0.0.1:{self.port}/")

    def test_actions_need_the_page_origin_and_json(self):
        with mock.patch.object(server.sessions, "focus") as focus:
            self.assertEqual(self.post("/api/focus", {"id": "abcd1234"}, Origin="https://evil.example")[0], 403)
            self.assertEqual(self.post("/api/focus", {"id": "abcd1234"}, **{"Content-Type": "text/plain"})[0], 403)
            focus.assert_not_called()

    def test_oversized_or_broken_bodies(self):
        status, _, _ = self.ask("POST", "/api/refresh", "x", {"Origin": f"http://127.0.0.1:{self.port}",
                                "Content-Type": "application/json", "Content-Length": "-5"})
        self.assertEqual(status, 400)

    def test_focus_reaches_the_session(self):
        with mock.patch.object(server.sessions, "focus", return_value=(None, "Brought VS Code to the front.")) as focus:
            status, data, _ = self.post("/api/focus", {"id": "abcd1234"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["note"], "Brought VS Code to the front.")
        focus.assert_called_once()

    def test_mute(self):
        with mock.patch.object(config, "set_muted") as set_muted:
            status, data, _ = self.post("/api/mute", {"id": "abcd1234", "muted": True})
        self.assertEqual((status, json.loads(data)["muted"]), (200, True))
        set_muted.assert_called_once_with("abcd1234", True, keep={"abcd1234"})
        self.assertEqual(self.post("/api/mute", {"id": "gone", "muted": True})[0], 404)


class Notifications(unittest.TestCase):
    def title(self, state, was_state="working", replies=False, **extra):
        s = dict(SESSION, state=state, updatedAt=200.0, **extra)
        return server.notification_title(s, (was_state, 100.0), dict(CFG, notify_replies=replies))

    def test_needs_you_always_notifies(self):
        self.assertEqual(self.title("decision"), "app: decision needed")
        self.assertEqual(self.title("question"), "app: asked you something")
        self.assertEqual(self.title("approval"), "app: needs approval")

    def test_replies_only_when_asked_for(self):
        self.assertIsNone(self.title("done"))
        self.assertEqual(self.title("done", replies=True), "app: new reply")

    def test_emoji_goes_first(self):
        self.assertEqual(self.title("failed", label={"color": "", "emoji": "🚀"}), "🚀 app: failed")

    def test_muted_sessions_stay_quiet(self):
        board = server.Board(1)
        board.previous = {"pid:7": ("working", 100.0)}
        with mock.patch.object(config, "load", return_value=dict(CFG, mac_notifications=True)), \
             mock.patch.object(server.hosts, "looking_at", return_value=False), \
             mock.patch.object(server.notify, "send", return_value=True) as send, \
             mock.patch.object(server, "log"):
            board.announce([dict(SESSION, state="decision", updatedAt=200.0, muted=True)])
            send.assert_not_called()
            board.previous = {"pid:7": ("working", 100.0)}
            board.announce([dict(SESSION, state="decision", updatedAt=200.0)])
            send.assert_called_once()


if __name__ == "__main__":
    unittest.main()
