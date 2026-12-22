"""Claude Board: a local web page showing every Claude Code session and whether it needs you.

    python3 server.py                  # http://127.0.0.1:47411
    python3 server.py --setup          # first run: build the helper, allow notifications, check everything
    python3 server.py --doctor         # what's working, what isn't, and how to fix it
    python3 server.py --port N --no-browser
    python3 server.py --install        # start automatically at login (macOS)
    python3 server.py --uninstall
    python3 server.py --remote         # open it on your phone too, through Tailscale (--remote off to stop)
    python3 server.py --version
"""

from __future__ import annotations

import argparse
import errno
import json
import os
import platform
import plistlib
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
import remote
import sessions

HERE = Path(__file__).resolve().parent
PAGE = HERE / "index.html"
ICONS = HERE / "icons"
STATIC = {  # path -> (file, type); a fixed list, so nothing else on disk can be read
    "/icon.svg": (ICONS / "icon.svg", "image/svg+xml"),
    "/icon-192.png": (ICONS / "icon-192.png", "image/png"),
    "/icon-512.png": (ICONS / "icon-512.png", "image/png"),
}
MANIFEST = json.dumps({  # so "Add to Home screen" on a phone gives it a name, an icon and its own window
    "name": "Claude Board", "short_name": "Claude Board", "start_url": "/", "scope": "/", "display": "standalone",
    "background_color": "#f3f1ec", "theme_color": "#f3f1ec",
    "icons": [{"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"},
              {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png"},
              {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
              {"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml"}],
}).encode()
# Sent by Tailscale or another proxy, never by a browser on this Mac: such a request has to pass the
# Tailscale check even when it names 127.0.0.1, so a proxy that rewrites the address can't pass as local.
PROXY_HEADERS = ("Tailscale-User-Login", "Tailscale-User-Name", "X-Forwarded-For", "X-Forwarded-Host",
                 "X-Forwarded-Proto", "Forwarded")
# What a phone may do. The rest acts on the Mac itself (switching tabs, System Settings, Mac notifications).
REMOTE_ACTIONS = {"/api/label", "/api/mute", "/api/refresh"}
LABEL, AGENT = doctor.LABEL, doctor.AGENT
LOG = config.LOG
BROWSER_IDS = {  # browser name from the page -> macOS bundle id (a fixed list, so nothing else reaches `open`)
    "brave": "com.brave.Browser", "chrome": "com.google.Chrome", "safari": "com.apple.Safari",
    "arc": "company.thebrowser.Browser", "edge": "com.microsoft.edgemac", "firefox": "org.mozilla.firefox",
}
FAST, SLOW = 3, 10  # seconds between scans while the page is open / while nobody is looking
MAX_BODY = 64 * 1024


def log(message: str) -> None:
    """One line in the server's output (the log file, when it runs as a login item)."""
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}", flush=True)


def display_name(s: dict) -> str:
    name = s.get("name") or ""
    return name if " " in name.strip() else (s.get("project") or name or "A session")


NEEDS_YOU = {"decision": "decision needed", "question": "asked you something", "approval": "needs approval",
             "failed": "failed"}


def notification_title(s: dict, was: tuple[str, float], cfg: dict) -> str | None:
    """The title for a notification about this change, or None if it isn't worth one."""
    state, at = s["state"], s["updatedAt"]
    fresh = state != was[0] or at > was[1]
    if state in NEEDS_YOU and fresh:
        what = NEEDS_YOU[state]
    elif state in ("done", "quiet") and at > was[1] and cfg.get("notify_replies"):
        what = "new reply"
    else:
        return None
    emoji = (s.get("label") or {}).get("emoji") or ""
    return f"{emoji + ' ' if emoji else ''}{display_name(s)}: {what}"


class Board:
    def __init__(self, port: int) -> None:
        self.port = port
        self.lock = threading.Lock()
        self.data: list[dict] = []
        self.scanned_at = 0.0   # last scan that worked
        self.checked_at = 0.0   # last scan attempt, worked or not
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
                    self.checked_at = time.time()
                log(f"scan failed: {exc}")
            else:
                with self.lock:
                    self.data, self.scanned_at, self.problem = data, time.time(), sessions.problem
                    self.checked_at = self.scanned_at
                self.announce(data)
            viewed = time.time() - self.viewed_at < 60
            self.wake.wait(FAST if viewed else SLOW)
            self.wake.clear()

    def announce(self, data: list[dict]) -> None:
        """Desktop notifications for sessions that newly need you or failed, and (if you want them) new replies."""
        cfg = config.load()
        current = {}
        for s in data:
            key = f"pid:{s['pid']}" if s.get("pid") else s["sessionId"] or s["id"]
            current[key] = (s["state"], s["updatedAt"])
            if self.previous is None or not cfg["mac_notifications"] or s.get("muted"):
                continue
            was = self.previous.get(key)
            if not was or was == current[key]:
                continue
            title = notification_title(s, was, cfg)
            if title and not hosts.looking_at(s):
                body = s["decision"] or s["waitingFor"] or s["summary"]
                ok = notify.send(title, body, s["sessionId"] or s["id"], self.port, sound=cfg["notify_sound"])
                log(f"notified: {title}" if ok else f"notification failed: {title} ({notify.last_error or 'no detail'})")
        self.previous = current

    def get(self) -> tuple[list[dict], float, str]:
        with self.lock:
            return self.data, self.scanned_at, self.problem

    def checked(self) -> float:
        with self.lock:
            return self.checked_at

    def find(self, sid: str) -> dict | None:
        return next((s for s in self.get()[0] if sid and (s["sessionId"] == sid or s["id"] == sid)), None)


def notify_info() -> dict:
    cfg = config.load()
    return {"mac": cfg["mac_notifications"], "replies": cfg["notify_replies"], "sound": cfg["notify_sound"],
            **notify.method()}


def make_handler(board: Board, port: int, gate: remote.Gate | None = None):
    hosts_ok = {f"127.0.0.1:{port}", f"localhost:{port}"}
    origins = {f"http://{h}" for h in hosts_ok}
    gate = gate or remote.Gate()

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

        def _who(self) -> str:
            """"local", "remote" (your own phone, through Tailscale), or "" after refusing the request."""
            # This machine, by name, so other websites can't read it (DNS rebinding)...
            host = self.headers.get("Host") or ""
            if host in hosts_ok and not any(h in self.headers for h in PROXY_HEADERS):
                return "local"
            # ...or this Mac's tailnet name, from one of your phones or tablets, with --remote on. Tailscale
            # adds the device's address last, after anything the device itself put in the header.
            device = (self.headers.get("X-Forwarded-For") or "").split(",")[-1].strip()
            ok, why = gate.check(host, self.headers.get("Tailscale-User-Login") or "", device)
            if ok:
                return "remote"
            if why and not self.path.startswith("/api/"):
                self._send(HTTPStatus.FORBIDDEN, why.encode(), "text/plain; charset=utf-8")
            else:
                self._json({"error": why or "bad host"}, HTTPStatus.FORBIDDEN)
            return ""

        def do_GET(self) -> None:
            who = self._who()
            if not who:
                return
            if self.headers.get("Host", "").startswith("localhost:") and self.path in ("/", "/index.html"):
                # One address, so what you've marked handled or seen (kept by the browser per address) is in one place.
                self.send_response(HTTPStatus.FOUND)
                self.send_header("Location", f"http://127.0.0.1:{port}/")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if self.path in ("/", "/index.html"):
                self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            elif self.path == "/api/sessions":
                board.viewed_at = time.time()
                data, at, problem = board.get()
                self._json({"sessions": data, "scannedAt": at, "checkedAt": board.checked(), "now": time.time(),
                            "problem": problem, "hidden": sessions.hidden, "notify": notify_info(),
                            "remote": who == "remote"})
            elif self.path == "/manifest.webmanifest":
                self._send(200, MANIFEST, "application/manifest+json")
            elif self.path in STATIC and STATIC[self.path][0].is_file():
                self._send(200, STATIC[self.path][0].read_bytes(), STATIC[self.path][1])
            else:
                self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:
            who = self._who()
            if not who:
                return
            # Actions must come from this page: same origin, and JSON (which forms can't send).
            page = origins if who == "local" else {f"https://{self.headers.get('Host')}"}
            if self.headers.get("Origin") not in page or not self.headers.get("Content-Type", "").startswith("application/json"):
                self._json({"error": "forbidden"}, HTTPStatus.FORBIDDEN)
                return
            if who == "remote" and self.path not in REMOTE_ACTIONS:
                self._json({"error": "That only works on the Mac itself."}, HTTPStatus.FORBIDDEN)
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
                kinds = [(s.get("host") or {}).get("kind") for s in board.get()[0] if s.get("kind") != "background"]
                prefer = "iterm" if kinds.count("iterm") > kinds.count("terminal") else "terminal"
                error, note = sessions.focus(session, prefer)
                if error:
                    log(f"open failed for {display_name(session)}: {error}")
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
                changes = {key: body[name] for name, key in (("macNotifications", "mac_notifications"),
                           ("notifyReplies", "notify_replies"), ("notifySound", "notify_sound"))
                           if isinstance(body.get(name), bool)}
                if changes:
                    config.save(changes)
                self._json({"notify": notify_info()})
            elif self.path == "/api/mute":
                session = board.find(str(body.get("id", "")))
                if not session or not session["sessionId"] or not isinstance(body.get("muted"), bool):
                    self._json({"error": "That session has closed."}, HTTPStatus.NOT_FOUND)
                    return
                live = {s["sessionId"] for s in board.get()[0] if s["sessionId"]}
                config.set_muted(session["sessionId"], body["muted"], keep=live)
                session["muted"] = body["muted"]
                board.wake.set()
                self._json({"ok": True, "muted": body["muted"]})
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


def login_plist(port: int) -> bytes:
    """The launchd job, written with plistlib so any folder name (with &, <, quotes) stays valid."""
    path = os.pathsep.join(dict.fromkeys([
        str(Path(sessions.find_claude() or "/usr/local/bin/claude").parent), "/opt/homebrew/bin", "/usr/local/bin",
        "/usr/bin", "/bin", "/usr/sbin", "/sbin"]))
    return plistlib.dumps({
        "Label": LABEL,
        "ProgramArguments": [sys.executable, str(HERE / "server.py"), "--no-browser", "--port", str(port)],
        "WorkingDirectory": str(HERE),
        "EnvironmentVariables": {"PATH": path},
        "RunAtLoad": True,
        "KeepAlive": True,
        "StandardOutPath": str(LOG),
        "StandardErrorPath": str(LOG),
    })


def _bootout(agent: Path) -> None:
    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(agent)], capture_output=True)


LOCK = config.CONFIG_DIR / "server.lock"


def hold_lock(port: int):
    """Make sure only one copy runs with these settings; two would send every notification twice.
    Returns the open lock file (keep it open), or exits with a message if another copy has it."""
    try:
        import fcntl
    except ImportError:  # not on macOS or Linux: no check
        return None
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    f = open(LOCK, "a+")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.seek(0)
        other = f.read().strip() or "another copy"
        sys.exit(f"Claude Board is already running ({other}). Use that one, or stop it first: "
                 "two copies would send every notification twice.")
    f.seek(0)
    f.truncate()
    f.write(f"process {os.getpid()}, http://127.0.0.1:{port}/")
    f.flush()
    return f


def lock_taken() -> bool:
    try:
        import fcntl
        with open(LOCK, "a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(f, fcntl.LOCK_UN)
        return False
    except ImportError:
        return False
    except OSError:
        return True


def install(port: int) -> None:
    """A macOS login item that keeps the server running."""
    if platform.system() != "Darwin":
        sys.exit("--install sets up a macOS login item. On Linux, run server.py from a systemd user service instead.")
    where = doctor.protected_folder(HERE)
    if where:
        print(f"! Claude Board is in your {where.name} folder. macOS often keeps background programs out of it, so the\n"
              f"  login item may not start. If it doesn't, move the folder (for example to ~/claude-board) and run\n"
              f"  --install again.\n")
    if doctor.OLD_AGENT.exists():  # the login item from before the rename
        _bootout(doctor.OLD_AGENT)
        doctor.OLD_AGENT.unlink(missing_ok=True)
    AGENT.parent.mkdir(parents=True, exist_ok=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    _bootout(AGENT)
    time.sleep(0.5)
    if lock_taken():  # a copy started by hand is still running; the login item couldn't start next to it
        sys.exit("Claude Board is already running in a terminal. Stop it there (Ctrl+C), then run --install again.")
    AGENT.write_bytes(login_plist(port))
    result = subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(AGENT)], capture_output=True, text=True)
    if result.returncode:
        sys.exit(f"Couldn't start the login item: {result.stderr.strip()}")
    for _ in range(20):  # make sure it actually came up
        time.sleep(0.5)
        if doctor.check_port(port).status == "ok":
            print(f"Installed. It starts at login and is running now: http://127.0.0.1:{port}/\nLog: {LOG}")
            return
    print(f"The login item is installed, but the server didn't answer on port {port}.")
    for line in doctor.log_tail():
        print(f"  {line}")
    sys.exit("Run python3 server.py --doctor for what to do next.")


def uninstall() -> None:
    for agent in (AGENT, doctor.OLD_AGENT):
        _bootout(agent)
        agent.unlink(missing_ok=True)
    print("Removed the login item. The server is stopped.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=config.load()["port"])
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--setup", action="store_true", help="first run: build the helper, allow notifications, check everything")
    parser.add_argument("--doctor", action="store_true", help="check what's working and how to fix what isn't")
    parser.add_argument("--install", action="store_true", help="start automatically at login (macOS)")
    parser.add_argument("--uninstall", action="store_true", help="remove the login item")
    parser.add_argument("--remote", nargs="?", const="on", choices=["on", "off"],
                        help="open the board on your phone through Tailscale (off to stop)")
    parser.add_argument("--version", action="version", version=f"Claude Board {config.VERSION}")
    args = parser.parse_args()
    if args.doctor:
        sys.exit(doctor.report(doctor.run(send_test=True, port=args.port), f"Claude Board {config.VERSION}: health check"))
    if args.setup:
        code = doctor.report(doctor.run(send_test=True, fix=True, port=args.port), f"Claude Board {config.VERSION}: setup")
        print("Start it with: python3 server.py" + ("" if args.port == 47411 else f" --port {args.port}")
              + "   (or python3 server.py --install to start it at every login)\n")
        sys.exit(code)
    if args.install:
        return install(args.port)
    if args.uninstall:
        return uninstall()
    if args.remote:
        sys.exit(remote.setup(args.port, args.remote == "on"))

    lock = hold_lock(args.port)
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), None)
    except OSError as exc:
        if exc.errno == errno.EADDRINUSE:
            sys.exit(f"Port {args.port} is already in use. Is Claude Board already running? "
                     f"Try http://127.0.0.1:{args.port}/ or start with --port <another number>.")
        raise
    server.instance_lock = lock  # held open for as long as the server runs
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
