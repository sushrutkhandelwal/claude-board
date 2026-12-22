"""Opening the board on your phone, through Tailscale.

Claude Board only ever listens on 127.0.0.1. `tailscale serve` passes requests from your tailnet to
it over HTTPS. It says which account sent each one in a Tailscale-User-Login header (which it strips
from anything a device sends itself), and which device in X-Forwarded-For. The server accepts a
request that comes this way only when all of these hold:

- the `remote` setting is on (`--remote` turns it on),
- the address is this Mac's own tailnet name,
- the account is the one this Mac is signed in with,
- the device is on that account and is a phone or tablet (iOS, iPadOS, Android), this Mac itself,
  or a device named in the `remote_devices` setting. So an always-on server or virtual machine
  signed in with your account can't read the board unless you name it.

    python3 server.py --remote        # share the board with your phones and tablets
    python3 server.py --remote off    # stop
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time

import config

APP_CLI = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
PHONES = {"ios", "android"}  # what Tailscale calls iPhones and iPads, and Android devices
ADMIN_DNS = "https://login.tailscale.com/admin/dns"


def find_tailscale() -> str | None:
    """The tailscale command, even from a login item whose PATH is minimal."""
    found = shutil.which("tailscale")
    if found:
        return found
    for path in ("/opt/homebrew/bin/tailscale", "/usr/local/bin/tailscale", APP_CLI):
        if os.access(path, os.X_OK):
            return path
    return None


def _run(args: list[str], timeout: int = 15) -> subprocess.CompletedProcess | None:
    tailscale = find_tailscale()
    if not tailscale:
        return None
    try:
        return subprocess.run([tailscale, *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None


def _said(out: subprocess.CompletedProcess) -> str:
    lines = (out.stderr or out.stdout or "").strip().splitlines()
    return lines[-1][:200] if lines else f"exit code {out.returncode}"


def identity() -> dict:
    """This Mac on Tailscale: {"problem", "name", "login", "https", "devices"}, where devices maps each
    tailnet address to {"name", "dns", "os", "mine", "self"}. problem is "" when all is well."""
    me = {"problem": "", "name": "", "login": "", "https": False, "devices": {}}
    out = _run(["status", "--json"])
    if out is None:
        me["problem"] = ("Tailscale isn't installed." if not find_tailscale()
                         else "Tailscale didn't answer. Is the Tailscale app running?")
        return me
    try:
        data = json.loads(out.stdout or "")
    except ValueError:
        data = None
    if not isinstance(data, dict):
        me["problem"] = f"Tailscale didn't answer: {_said(out)}"
        return me
    if data.get("BackendState") != "Running":
        state = str(data.get("BackendState") or "not connected")
        me["problem"] = f"Tailscale isn't connected ({state}). Open Tailscale and sign in."
        return me
    self_ = data.get("Self") if isinstance(data.get("Self"), dict) else {}
    users = data.get("User") if isinstance(data.get("User"), dict) else {}
    user = users.get(str(self_.get("UserID"))) or {}
    me["name"] = str(self_.get("DNSName") or "").rstrip(".").lower()
    me["login"] = str(user.get("LoginName") or "") if isinstance(user, dict) else ""
    me["https"] = me["name"] in [str(d).rstrip(".").lower() for d in data.get("CertDomains") or []]
    peers = data.get("Peer") if isinstance(data.get("Peer"), dict) else {}
    for node in [self_, *peers.values()]:
        if not isinstance(node, dict):
            continue
        device = {"name": str(node.get("HostName") or ""), "dns": str(node.get("DNSName") or "").rstrip(".").lower(),
                  "os": str(node.get("OS") or "").lower(), "self": node is self_,
                  "mine": node.get("UserID") == self_.get("UserID") and not node.get("Tags")}
        for ip in node.get("TailscaleIPs") or []:
            me["devices"][str(ip)] = device
    if self_.get("Tags"):
        me["problem"] = ("This Mac is a tagged device in Tailscale, so Tailscale doesn't say who sends each request, "
                         "and the board can't check that it's you. Use a Mac signed in with your own account.")
    elif not me["name"]:
        me["problem"] = "Tailscale didn't say this Mac's name. Turn on MagicDNS in Tailscale's admin page."
    elif not me["login"]:
        me["problem"] = "Tailscale didn't say which account this Mac uses."
    return me


def served(port: int, name: str) -> dict:
    """What Tailscale does with this port: {"to": where it passes requests, "funnel": open to the internet}."""
    out = _run(["serve", "status", "--json"])
    try:
        data = json.loads(out.stdout or "{}") if out else {}
    except ValueError:
        data = {}
    data = data if isinstance(data, dict) else {}
    where = f"{name}:{port}"
    def get(d, key):
        return d.get(key) if isinstance(d, dict) else None
    proxy = get(get(get(get(get(data, "Web"), where), "Handlers"), "/"), "Proxy")
    # Funnel started with `tailscale funnel` in a terminal (no --bg) is listed under Foreground.
    foreground = get(data, "Foreground")
    setups = [data, *(foreground.values() if isinstance(foreground, dict) else [])]
    return {"to": str(proxy or "").rstrip("/"), "funnel": any(get(get(c, "AllowFunnel"), where) for c in setups)}


def target(port: int) -> str:
    return f"http://127.0.0.1:{port}"


def address(name: str, port: int) -> str:
    return f"https://{name}:{port}/"


def device_allowed(device: dict, cfg: dict) -> bool:
    """This Mac, or one of your own phones and tablets, or a device you named in remote_devices."""
    if device["self"]:
        return True
    if not device["mine"]:
        return False
    if device["os"] in PHONES:
        return True
    named = {n.strip().lower() for n in cfg["remote_devices"]}
    return bool(named & {device["name"].lower(), device["dns"], device["dns"].split(".")[0]})


def allowed_names(me: dict, cfg: dict) -> list[str]:
    """The devices that may open the board now, other than this Mac, by name."""
    return sorted({d["name"] for d in me["devices"].values() if not d["self"] and device_allowed(d, cfg)})


class Gate:
    """Whether a request that came through Tailscale may see the board. What Tailscale knows (this
    Mac's name, its account, the devices) is asked at most once a minute, or every 10 seconds while
    a request doesn't match."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.me: dict | None = None
        self.asked = 0.0

    def _identity(self, stale_after: float) -> dict:
        with self.lock:
            if self.me is None or time.time() - self.asked > stale_after:
                self.me, self.asked = identity(), time.time()
            return self.me

    def check(self, host: str, login: str, address: str) -> tuple[bool, str]:
        """(allowed, why not). The reason is spelled out only to your own account's devices."""
        cfg = config.load()
        if not cfg["remote"] or not host or not login or not address:
            return False, ""
        name = host.rsplit(":", 1)[0].lower()
        for stale_after in (60, 10):  # the second look only if the first, cached one doesn't match
            me = self._identity(stale_after)
            if not me["name"] or name != me["name"] or login.lower() != me["login"].lower():
                continue
            device = me["devices"].get(address)
            if not device:
                continue  # a device Tailscale hasn't told us about yet
            if device_allowed(device, cfg):
                return True, ""
            if device["mine"]:
                return False, (f"Claude Board opens only on phones and tablets. To allow {device['name'] or 'this device'}, "
                               f'add "{device["name"]}" to remote_devices in {config.PATH}')
            return False, ""
        return False, ""

    def allows(self, host: str, login: str, address: str) -> bool:
        return self.check(host, login, address)[0]


def setup(port: int, on: bool) -> int:
    """`--remote` and `--remote off`. Returns the exit code."""
    if not on:
        out = _run(["serve", f"--https={port}", "off"])
        config.save({"remote": False})
        if out is not None and out.returncode and "not found" not in _said(out).lower():
            print(f"Stopped accepting requests from Tailscale, but Tailscale said: {_said(out)}\n"
                  f"Check with: tailscale serve status")
            return 1
        print("Stopped sharing. The board is on this Mac only again.")
        return 0

    me = identity()
    if me["problem"]:
        print(me["problem"])
        if not find_tailscale():
            print("Install it from https://tailscale.com/download, sign in on this Mac and on your phone, "
                  "then run --remote again.")
        return 1
    now = served(port, me["name"])
    if now["funnel"]:
        print(f"Tailscale Funnel is on for port {port}, which would put the board on the public internet.\n"
              f"Turn it off first: tailscale funnel --https={port} off")
        return 1
    if now["to"] != target(port):
        if not me["https"]:
            print("Tailscale may show a link to turn on HTTPS for your tailnet. Open it, approve, and this carries on.")
        tailscale = find_tailscale() or "tailscale"
        try:  # not captured: Tailscale may need to show that link
            code = subprocess.run([tailscale, "serve", "--bg", f"--https={port}", target(port)], timeout=600).returncode
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"Couldn't run tailscale serve: {exc}")
            return 1
        if code or served(port, me["name"])["to"] != target(port):
            print(f"Tailscale didn't set it up. Try it yourself: tailscale serve --bg --https={port} {target(port)}")
            return 1
    config.save({"remote": True})
    phones = allowed_names(me, config.load())
    print(f"\nShared with your phones and tablets on Tailscale:\n\n  {address(me['name'], port)}\n")
    print(f"Allowed now: {', '.join(phones) if phones else 'no phone or tablet yet: sign in to Tailscale on one'}.\n"
          f"Other computers signed in as you can't open it unless you add them to remote_devices in {config.PATH}")
    print("On your phone: turn Tailscale on, open that address, and add it to your home screen.")
    print("A card opens its session in the Claude app when Remote Control is on for that session.\n"
          "To have it on for every session: in Claude Code, /config, then Enable Remote Control for all sessions.")
    print("Your Mac has to be awake for the board, and your sessions, to answer.")
    print("To stop sharing: python3 server.py --remote off\n")
    return 0
