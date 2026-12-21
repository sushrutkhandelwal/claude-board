"""Claude Board: a local web page showing every Claude Code session and whether it needs you.

    python3 server.py                  # http://127.0.0.1:47411
    python3 server.py --setup          # first run: build the helper, allow notifications, check everything
    python3 server.py --doctor         # what's working, what isn't, and how to fix it
    python3 server.py --port N --no-browser
    python3 server.py --install        # start automatically at login (macOS)
    python3 server.py --uninstall
"""

from __future__ import annotations

import argparse
import errno
import json
import os
import platform
import subprocess
import sys
import threading
import time
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import config
import doctor
import hosts
import notify
import sessions

HERE = Path(__file__).resolve().parent
PAGE = HERE / "index.html"
LABEL, AGENT = doctor.LABEL, doctor.AGENT
LOG = Path.home() / "Library" / "Logs" / "claude-sessions.log"
BROWSER_IDS = {  # browser name from the page -> macOS bundle id (a fixed list, so nothing else reaches `open`)
    "brave": "com.brave.Browser", "chrome": "com.google.Chrome", "safari": "com.apple.Safari",
    "arc": "company.thebrowser.Browser", "edge": "com.microsoft.edgemac", "firefox": "org.mozilla.firefox",
}
FAST, SLOW = 3, 10  # seconds between scans while the page is open / while nobody is looking
MAX_BODY = 64 * 1024


def display_name(s: dict) -> str:
    name = s.get("name") or ""
    return name if " " in name.strip() else (s.get("project") or name or "A session")


class Board:
    def __init__(self, port: int) -> None:
        self.port = port
        self.lock = threading.Lock()
        self.data: list[dict] = []
        self.scanned_at = 0.0
        self.problem = ""
        self.viewed_at = 0.0
        self.previous: dict[str, tuple[str, float]] | None = None
        self.wake = threading.Event()

    def run(self) -> None:
        while True:
            try:
                data = sessions.snapshot()
            except Exception as exc:  # keep serving the last good list, and say why it's stale
                with self.lock:
                    self.problem = sessions.problem or f"Scanning sessions failed: {exc}"
                print(f"scan failed: {exc}", flush=True)
            else:
                with self.lock:
                    self.data, self.scanned_at, self.problem = data, time.time(), sessions.problem
                self.announce(data)
            viewed = time.time() - self.viewed_at < 60
            self.wake.wait(FAST if viewed else SLOW)
            self.wake.clear()

    def announce(self, data: list[dict]) -> None:
        """Desktop notifications for sessions that newly need you, failed, or have a new reply."""
        current = {}
        for s in data:
            key = f"pid:{s['pid']}" if s.get("pid") else s["sessionId"] or s["id"]
            current[key] = (s["state"], s["updatedAt"])
            if self.previous is None or not config.load()["mac_notifications"]:
                continue
            was = self.previous.get(key)
            if not was or was == current[key]:
                continue
            state, at = current[key]
            fresh = state != was[0] or at > was[1]
            name = display_name(s)
            title = None
            if state == "decision" and fresh:
                title = f"{name}: decision needed"
            elif state == "approval" and fresh:
                title = f"{name}: needs approval"
            elif state == "failed" and fresh:
                title = f"{name}: failed"
            elif state in ("done", "quiet") and at > was[1]:
                title = f"{name}: new reply"
            emoji = (s.get("label") or {}).get("emoji") or ""
            if title and emoji:
                title = f"{emoji} {title}"
            if title and not hosts.looking_at(s):
                notify.send(title, s["decision"] or s["waitingFor"] or s["summary"], s["sessionId"] or s["id"], self.port)
        self.previous = current

    def get(self) -> tuple[list[dict], float, str]:
        with self.lock:
            return self.data, self.scanned_at, self.problem

    def find(self, sid: str) -> dict | None:
        return next((s for s in self.get()[0] if sid and (s["sessionId"] == sid or s["id"] == sid)), None)


def notify_info() -> dict:
    return {"mac": config.load()["mac_notifications"], **notify.method()}


def make_handler(board: Board, port: int):
    hosts_ok = {f"127.0.0.1:{port}", f"localhost:{port}"}
    origins = {f"http://{h}" for h in hosts_ok}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:
            pass

        def _send(self, status: int, body: bytes, kind: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
                             "img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, payload, status: int = 200) -> None:
            self._send(status, json.dumps(payload).encode(), "application/json")

        def _allowed(self) -> bool:
            # Only this machine, by name, so other websites can't read it (DNS rebinding).
            if self.headers.get("Host") not in hosts_ok:
                self._json({"error": "bad host"}, HTTPStatus.FORBIDDEN)
                return False
            return True

        def do_GET(self) -> None:
            if not self._allowed():
                return
            if self.path in ("/", "/index.html"):
                self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            elif self.path == "/api/sessions":
                board.viewed_at = time.time()
                data, at, problem = board.get()
                self._json({"sessions": data, "scannedAt": at, "now": time.time(), "problem": problem,
                            "notify": notify_info()})
            else:
                self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:
            if not self._allowed():
                return
            # Actions must come from this page: same origin, and JSON (which forms can't send).
            if self.headers.get("Origin") not in origins or not self.headers.get("Content-Type", "").startswith("application/json"):
                self._json({"error": "forbidden"}, HTTPStatus.FORBIDDEN)
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if not 0 <= length <= MAX_BODY:
                    raise ValueError
                body = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError
            except ValueError:
                self._json({"error": "bad request"}, HTTPStatus.BAD_REQUEST)
                return
            if self.path == "/api/focus":
                session = board.find(str(body.get("id", "")))
                if not session:
                    self._json({"error": "That session has closed."}, HTTPStatus.NOT_FOUND)
                    return
                error, note = sessions.focus(session)
                if error:
                    self._json({"error": error}, HTTPStatus.CONFLICT)
                else:
                    self._json({"ok": True, "note": note or ""})
            elif self.path == "/api/label":
                folder = body.get("folder")
                if not isinstance(folder, str) or not any(x["cwd"] == folder for x in board.get()[0]):
                    self._json({"error": "No open session uses that folder."}, HTTPStatus.BAD_REQUEST)
                    return
                label = config.set_label(folder, body.get("color"), body.get("emoji"))
                board.wake.set()
                self._json({"ok": True, "label": label or {"color": "", "emoji": ""}})
            elif self.path == "/api/settings":
                if isinstance(body.get("macNotifications"), bool):
                    config.save({"mac_notifications": body["macNotifications"]})
                self._json({"notify": notify_info()})
            elif self.path == "/api/notify-test":
                ok = notify.send("Claude Board", "This is a test. If you can read it, notifications work.")
                self._json({"ok": ok, "notify": notify_info()})
            elif self.path == "/api/notify-register":
                # Get terminal-notifier listed in System Settings (and let macOS ask), then open its settings.
                notify.register()
                notify.open_settings()
                self._json({"ok": True, "notify": notify_info()})
            elif self.path == "/api/open-settings":
                # macOS notification settings, opened at the app's own entry when we know which one it is.
                app = BROWSER_IDS.get(str(body.get("browser", "")), "")
                if body.get("app") == "terminal-notifier":
                    app = notify.BUNDLE_ID
                elif body.get("app") == "script-editor":
                    app = "com.apple.ScriptEditor2"
                pane = "x-apple.systempreferences:com.apple.Notifications-Settings.extension"
                subprocess.run(["open", f"{pane}?id={app}" if app else pane], capture_output=True, timeout=10)
                self._json({"ok": True})
            elif self.path == "/api/refresh":
                board.wake.set()
                self._json({"ok": True})
            else:
                self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)

    return Handler


def install(port: int) -> None:
    """A macOS login item that keeps the server running."""
    if platform.system() != "Darwin":
        sys.exit("--install sets up a macOS login item. On Linux, run server.py from a systemd user service instead.")
    path = os.pathsep.join(dict.fromkeys([
        str(Path(sessions.find_claude() or "/usr/local/bin/claude").parent), "/opt/homebrew/bin", "/usr/local/bin",
        "/usr/bin", "/bin", "/usr/sbin", "/sbin"]))
    plist = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>{LABEL}</string>
  <key>ProgramArguments</key><array>
    <string>{sys.executable}</string><string>{HERE / 'server.py'}</string>
    <string>--no-browser</string><string>--port</string><string>{port}</string>
  </array>
  <key>WorkingDirectory</key><string>{HERE}</string>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>{path}</string></dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>{LOG}</string>
  <key>StandardErrorPath</key><string>{LOG}</string>
</dict></plist>
"""
    AGENT.parent.mkdir(parents=True, exist_ok=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(AGENT)], capture_output=True)
    AGENT.write_text(plist)
    result = subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(AGENT)], capture_output=True, text=True)
    if result.returncode:
        sys.exit(f"Couldn't start the login item: {result.stderr.strip()}")
    print(f"Installed. It starts at login and is running now: http://127.0.0.1:{port}/\nLog: {LOG}")


def uninstall() -> None:
    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(AGENT)], capture_output=True)
    AGENT.unlink(missing_ok=True)
    print("Removed the login item. The server is stopped.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=config.load()["port"])
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--setup", action="store_true", help="first run: build the helper, allow notifications, check everything")
    parser.add_argument("--doctor", action="store_true", help="check what's working and how to fix what isn't")
    parser.add_argument("--install", action="store_true", help="start automatically at login (macOS)")
    parser.add_argument("--uninstall", action="store_true", help="remove the login item")
    args = parser.parse_args()
    if args.doctor:
        sys.exit(doctor.report(doctor.run(send_test=True, port=args.port), "Claude Board: health check"))
    if args.setup:
        code = doctor.report(doctor.run(send_test=True, fix=True, port=args.port), "Claude Board: setup")
        print("Start it with: python3 server.py" + ("" if args.port == 47411 else f" --port {args.port}")
              + "   (or python3 server.py --install to start it at every login)\n")
        sys.exit(code)
    if args.install:
        return install(args.port)
    if args.uninstall:
        return uninstall()

    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), None)
    except OSError as exc:
        if exc.errno == errno.EADDRINUSE:
            sys.exit(f"Port {args.port} is already in use. Is the overview already running? "
                     f"Try http://127.0.0.1:{args.port}/ or start with --port <another number>.")
        raise
    board = Board(args.port)
    server.RequestHandlerClass = make_handler(board, args.port)
    threading.Thread(target=board.run, daemon=True).start()
    url = f"http://127.0.0.1:{args.port}/"
    print(f"Claude Board: {url}", flush=True)
    for note in doctor.startup_notes(args.port):
        print(f"  ! {note}", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
