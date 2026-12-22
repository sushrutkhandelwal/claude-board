"""Opening the board on a phone: the Remote Control link on each card, and who may see the board
through Tailscale.

    python3 -m unittest discover -s tests

Tailscale is never run: its answers are recorded shapes, passed in place of the command.
"""

import http.client
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
import doctor  # noqa: E402
import hosts  # noqa: E402
import remote  # noqa: E402
import server  # noqa: E402
import sessions  # noqa: E402

NAME = "studio-mac.tail1234.ts.net"
LOGIN = "alex@example.com"
PHONE, MAC, SERVER, MAC_ITSELF, FRIEND = "100.64.0.2", "100.64.0.3", "100.64.0.4", "100.64.0.1", "100.64.0.9"


def device(name, os, mine=True, self=False):
    return {"name": name, "dns": f"{name.lower()}.tail1234.ts.net", "os": os, "mine": mine, "self": self}


ME = {"problem": "", "name": NAME, "login": LOGIN, "https": True, "devices": {
    PHONE: device("Pixel", "android"), MAC: device("Work-Laptop", "macos"), SERVER: device("build-box", "linux"),
    MAC_ITSELF: device("studio-mac", "macos", self=True), FRIEND: device("Friends-iPhone", "ios", mine=False)}}
ON = dict(config.DEFAULTS, remote=True, decision_regexes=[], hidden_roots=[])
OFF = dict(ON, remote=False)


def bridge(cse, sid="s"):
    return json.dumps({"type": "bridge-session", "sessionId": sid, "bridgeSessionId": f"cse_{cse}", "lastSequenceNum": 3})


def chat(text):
    return json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}})


class RemoteControlLink(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "s.jsonl"
        sessions._bridges.clear()

    def tearDown(self):
        self.dir.cleanup()

    def write(self, *lines, mode="w"):
        with self.path.open(mode) as f:
            f.write("\n".join(lines) + "\n")
        return sessions.remote_control_id(self.path, self.path.stat().st_size)

    def test_newest_id_wins(self):
        self.assertEqual(self.write(bridge("01OLDOLDOLD1"), chat("hi"), bridge("01NEWNEWNEW2")), "01NEWNEWNEW2")

    def test_never_connected(self):
        self.assertEqual(self.write(chat("hi")), "")

    def test_an_id_quoted_in_a_message_is_not_a_connection(self):
        # e.g. Claude reading a transcript and repeating a line of it
        self.assertEqual(self.write(chat('{"type":"bridge-session","bridgeSessionId":"cse_01QUOTEDQUOTED"}')), "")

    def test_only_this_sessions_own_entries_count(self):
        # Another session's entry (a copied transcript), and the key inside a tool's output.
        tool = json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": [
            {"type": "bridge-session", "bridgeSessionId": "cse_01INSIDEATOOL1"}]}]}})
        self.assertEqual(self.write(bridge("01OTHEROTHER1", sid="other"), tool), "")

    def test_reads_back_only_so_far(self):
        self.path.write_text(bridge("01TOOFARBACK01") + "\n" + chat("x" * 5000) + "\n")
        with mock.patch.object(sessions, "BRIDGE_LOOK_BACK", 1024), mock.patch.object(sessions, "BRIDGE_CHUNK", 512), \
             mock.patch.object(sessions, "BRIDGE_OVERLAP", 512):
            self.assertEqual(sessions.remote_control_id(self.path, self.path.stat().st_size), "")
            # ...but a new connection is still noticed
            self.assertEqual(self.write(bridge("01NEWLYADDED01"), mode="a"), "01NEWLYADDED01")

    def test_later_lines_are_read_without_starting_over(self):
        self.assertEqual(self.write(bridge("01FIRSTFIRST1")), "01FIRSTFIRST1")
        with mock.patch.object(sessions, "BRIDGE_CHUNK", 1):  # a fresh look from the end would be slow; this mustn't need one
            self.assertEqual(self.write(chat("more"), bridge("01SECONDSECOND"), mode="a"), "01SECONDSECOND")
            self.assertEqual(self.write(chat("and more"), mode="a"), "01SECONDSECOND")

    def test_an_id_far_back_and_across_a_chunk_edge(self):
        self.path.write_text(bridge("01FARBACKFARBACK") + "\n" + (chat("x" * 200) + "\n") * 50)
        for chunk in (64, 100, 333, 1 << 20):
            sessions._bridges.clear()
            with mock.patch.object(sessions, "BRIDGE_CHUNK", chunk), mock.patch.object(sessions, "BRIDGE_OVERLAP", 300):
                self.assertEqual(sessions.remote_control_id(self.path, self.path.stat().st_size), "01FARBACKFARBACK")

    def test_the_card_gets_the_claude_app_link(self):
        agents = [{"id": "a1", "sessionId": "s", "kind": "interactive", "status": "idle", "cwd": "/Users/alex/app"}]
        self.write(chat("Done."), bridge("01AbCdEfGhJkMnPqRsTuVwXyZ2"))
        sessions._parsed.clear()
        with mock.patch.object(sessions, "list_agents", return_value=agents), \
             mock.patch.object(sessions, "transcript_path", return_value=self.path), \
             mock.patch.object(hosts, "process_table", return_value={}), \
             mock.patch.object(config, "labels", return_value={}), \
             mock.patch.object(config, "load", return_value=OFF):
            s = sessions.snapshot()[0]
        self.assertEqual(s["remoteUrl"], "https://claude.ai/code/session_01AbCdEfGhJkMnPqRsTuVwXyZ2")


def ran(payload, code=0):
    return subprocess.CompletedProcess([], code, json.dumps(payload) if not isinstance(payload, str) else payload, "")


STATUS = {"BackendState": "Running", "CertDomains": [NAME],
          "Self": {"DNSName": NAME + ".", "HostName": "studio-mac", "OS": "macOS", "UserID": 42, "TailscaleIPs": [MAC_ITSELF]},
          "User": {"42": {"LoginName": LOGIN}},
          "Peer": {"k1": {"DNSName": "pixel.tail1234.ts.net.", "HostName": "Pixel", "OS": "android", "UserID": 42,
                          "TailscaleIPs": [PHONE, "fd7a::2"]},
                   "k2": {"DNSName": "friends-iphone.tail1234.ts.net.", "HostName": "Friends-iPhone", "OS": "iOS",
                          "UserID": 77, "TailscaleIPs": [FRIEND]}}}


class Tailscale(unittest.TestCase):
    def identity(self, payload):
        with mock.patch.object(remote, "_run", return_value=ran(payload) if payload is not None else None), \
             mock.patch.object(remote, "find_tailscale", return_value="/x/tailscale"):
            return remote.identity()

    def test_this_mac_on_the_tailnet(self):
        me = self.identity(STATUS)
        self.assertEqual({k: me[k] for k in ("problem", "name", "login", "https")},
                         {"problem": "", "name": NAME, "login": LOGIN, "https": True})
        self.assertEqual(me["devices"][PHONE], device("Pixel", "android"))
        self.assertEqual(me["devices"]["fd7a::2"]["name"], "Pixel")
        self.assertTrue(me["devices"][MAC_ITSELF]["self"])
        self.assertFalse(me["devices"][FRIEND]["mine"])

    def test_https_not_turned_on(self):
        self.assertFalse(self.identity(dict(STATUS, CertDomains=None))["https"])

    def test_signed_out(self):
        self.assertIn("isn't connected", self.identity(dict(STATUS, BackendState="NeedsLogin"))["problem"])

    def test_a_tagged_mac_cant_tell_who_is_asking(self):
        tagged = dict(STATUS, Self=dict(STATUS["Self"], Tags=["tag:server"]))
        self.assertIn("tagged device", self.identity(tagged)["problem"])

    def test_not_answering(self):
        self.assertIn("didn't answer", self.identity(None)["problem"])

    def test_what_serve_does_with_the_port(self):
        conf = {"TCP": {"47411": {"HTTPS": True}},
                "Web": {f"{NAME}:47411": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:47411"}}}}}
        with mock.patch.object(remote, "_run", return_value=ran(conf)):
            self.assertEqual(remote.served(47411, NAME), {"to": "http://127.0.0.1:47411", "funnel": False})
        with mock.patch.object(remote, "_run", return_value=ran(dict(conf, AllowFunnel={f"{NAME}:47411": True}))):
            self.assertTrue(remote.served(47411, NAME)["funnel"])
        with mock.patch.object(remote, "_run", return_value=ran({})):
            self.assertEqual(remote.served(47411, NAME), {"to": "", "funnel": False})
        # `tailscale funnel` left running in a terminal
        fg = {"Foreground": {"abc": {"AllowFunnel": {f"{NAME}:47411": True}}}}
        with mock.patch.object(remote, "_run", return_value=ran(fg)):
            self.assertTrue(remote.served(47411, NAME)["funnel"])


class Gate(unittest.TestCase):
    def check(self, host=f"{NAME}:47411", login=LOGIN, address=PHONE, cfg=ON):
        gate = remote.Gate()
        with mock.patch.object(config, "load", return_value=cfg), mock.patch.object(remote, "identity", return_value=ME):
            return gate.check(host, login, address)

    def test_your_phone_on_this_macs_name(self):
        self.assertTrue(self.check()[0])
        self.assertTrue(self.check(host=NAME.upper(), login=LOGIN.upper())[0])
        self.assertTrue(self.check(address=MAC_ITSELF)[0])  # this Mac, through its own tailnet name

    def test_your_other_computers_need_naming(self):
        ok, why = self.check(address=MAC)
        self.assertFalse(ok)
        self.assertIn('add "Work-Laptop" to remote_devices', why)
        self.assertFalse(self.check(address=SERVER)[0])
        named = dict(ON, remote_devices=["work-laptop"])
        self.assertTrue(self.check(address=MAC, cfg=named)[0])
        self.assertFalse(self.check(address=SERVER, cfg=named)[0])

    def test_everyone_else_is_refused_without_a_reason(self):
        for kwargs in ({"login": "someone@else.com"}, {"login": ""}, {"host": "evil.example"},
                       {"host": f"{NAME}.evil.example"}, {"address": FRIEND}, {"address": "100.64.0.99"}, {"address": ""}):
            self.assertEqual(self.check(**kwargs), (False, ""), kwargs)

    def test_nothing_until_turned_on(self):
        self.assertEqual(self.check(cfg=OFF), (False, ""))


SESSION = {"id": "abcd1234", "sessionId": "abcd1234", "pid": 7, "name": "", "project": "app", "cwd": "/Users/alex/app",
           "state": "done", "updatedAt": 100.0, "decision": "", "waitingFor": "", "summary": "Done.",
           "label": {"color": "", "emoji": ""}, "muted": False, "remoteUrl": ""}


class FromThePhone(unittest.TestCase):
    """A real server, reached the way `tailscale serve` reaches it."""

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

    def setUp(self):
        patches = [mock.patch.object(config, "load", return_value=ON), mock.patch.object(remote, "identity", return_value=ME)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def ask(self, method, path, body=None, login=LOGIN, device=PHONE, **headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        h = {"Host": f"{NAME}:47411", "Tailscale-User-Login": login, "X-Forwarded-For": device}
        h.update(headers)
        conn.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
        r = conn.getresponse()
        data = r.read()
        conn.close()
        return r.status, data, dict(r.getheaders())

    def post(self, path, body, **headers):
        h = {"Origin": f"https://{NAME}:47411", "Content-Type": "application/json"}
        h.update(headers)
        return self.ask("POST", path, body, **h)

    def test_the_board_and_its_data(self):
        self.assertEqual(self.ask("GET", "/")[0], 200)
        status, data, _ = self.ask("GET", "/api/sessions")
        self.assertEqual((status, json.loads(data)["remote"]), (200, True))

    def test_the_mac_itself_is_not_remote(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("GET", "/api/sessions", headers={"Host": f"127.0.0.1:{self.port}"})
        r = conn.getresponse()
        self.assertFalse(json.loads(r.read())["remote"])
        conn.close()

    def test_a_proxied_request_never_passes_as_local(self):
        # If Tailscale (or any proxy) handed on 127.0.0.1 as the address, the request must still prove who it is.
        self.assertEqual(self.ask("GET", "/api/sessions", Host=f"127.0.0.1:{self.port}")[0], 403)
        self.assertEqual(self.ask("GET", "/api/sessions", Host=f"127.0.0.1:{self.port}", login="",
                                  **{"X-Forwarded-For": "100.64.0.9"})[0], 403)

    def test_your_laptop_is_told_how_to_allow_itself(self):
        status, data, headers = self.ask("GET", "/", device=MAC)
        self.assertEqual((status, headers["Content-Type"]), (403, "text/plain; charset=utf-8"))
        self.assertIn(b"remote_devices", data)

    def test_only_the_address_tailscale_added_counts(self):
        # A device can put anything in X-Forwarded-For; Tailscale adds the real address after it.
        self.assertEqual(self.ask("GET", "/api/sessions", device=f"{PHONE}, {SERVER}")[0], 403)
        self.assertEqual(self.ask("GET", "/api/sessions", device=f"{SERVER}, {PHONE}")[0], 200)

    def test_someone_else_on_the_tailnet(self):
        self.assertEqual(self.ask("GET", "/api/sessions", login="someone@else.com")[0], 403)
        self.assertEqual(self.ask("GET", "/", login="")[0], 403)

    def test_phone_can_label_and_mute_but_not_work_the_mac(self):
        with mock.patch.object(config, "set_muted"):
            self.assertEqual(self.post("/api/mute", {"id": "abcd1234", "muted": True})[0], 200)
        with mock.patch.object(server.sessions, "focus") as focus, \
             mock.patch.object(server.subprocess, "run") as run, \
             mock.patch.object(server.notify, "send") as send:
            for path in ("/api/focus", "/api/open-settings", "/api/notify-test", "/api/settings"):
                self.assertEqual(self.post(path, {"id": "abcd1234"})[0], 403, path)
            focus.assert_not_called(), run.assert_not_called(), send.assert_not_called()

    def test_actions_need_the_phone_pages_own_origin(self):
        with mock.patch.object(config, "set_muted") as set_muted:
            self.assertEqual(self.post("/api/mute", {"id": "abcd1234", "muted": True},
                                       Origin=f"http://127.0.0.1:{self.port}")[0], 403)
            self.assertEqual(self.post("/api/mute", {"id": "abcd1234", "muted": True}, Origin="https://evil.example")[0], 403)
            set_muted.assert_not_called()

    def test_home_screen_files(self):
        status, data, headers = self.ask("GET", "/manifest.webmanifest")
        self.assertEqual((status, json.loads(data)["start_url"]), (200, "/"))
        status, data, headers = self.ask("GET", "/icon-192.png")
        self.assertEqual((status, headers["Content-Type"], data[:4]), (200, "image/png", b"\x89PNG"))
        self.assertEqual(self.ask("GET", "/server.py")[0], 404)
        self.assertEqual(self.ask("GET", "/icons/../server.py")[0], 404)


class Doctor(unittest.TestCase):
    def check(self, cfg=ON, me=ME, serve=None):
        serve = serve or {"to": "http://127.0.0.1:47411", "funnel": False}
        with mock.patch.object(config, "load", return_value=cfg), \
             mock.patch.object(remote, "identity", return_value=me), \
             mock.patch.object(remote, "served", return_value=serve):
            return doctor.check_remote(47411)

    def test_off_is_optional(self):
        self.assertEqual(self.check(cfg=OFF).status, "info")

    def test_shared(self):
        c = self.check()
        self.assertEqual(c.status, "ok")
        self.assertEqual(c.detail, f"Pixel can open https://{NAME}:47411/")

    def test_no_phone_yet(self):
        me = dict(ME, devices={MAC: device("Work-Laptop", "macos")})
        self.assertEqual(self.check(me=me).status, "warn")

    def test_open_to_the_internet_is_a_failure(self):
        c = self.check(serve={"to": "http://127.0.0.1:47411", "funnel": True})
        self.assertEqual(c.status, "fail")
        self.assertIn("tailscale funnel --https=47411 off", c.fix[0])

    def test_not_passed_on(self):
        self.assertEqual(self.check(serve={"to": "", "funnel": False}).status, "fail")

    def test_tailscale_signed_out(self):
        self.assertEqual(self.check(me=dict(ME, problem="Tailscale isn't connected.")).status, "fail")


if __name__ == "__main__":
    unittest.main()
