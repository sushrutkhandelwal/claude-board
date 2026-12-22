# Working on Claude Board

Notes for coding agents changing this code. To install Claude Board for someone, follow the "For coding agents" section of README.md instead.

## Shape of it

- **Standard library only.** Python 3.9+, no packages, and no build step. Keep it that way.
- **`index.html` is the whole front end:** vanilla JS, no external scripts, fonts or styles. The server's Content-Security-Policy allows only `'self'` plus inline code, so anything external would be blocked anyway.
- **The data flow:**
  1. `claude agents --json` lists the sessions.
  2. `sessions.read_transcript()` reads the newest entries of each `~/.claude/projects/*/<sessionId>.jsonl`.
  3. `sessions.classify()` decides the state.
  4. `server.py` scans every 3s while the page is open, and every 10s otherwise. It serves `/api/sessions` and sends desktop notifications on state changes.
- **Paths and names live in `config.py`:** settings, labels and muted sessions in `~/.config/claude-board`, the cache, the log, the login item label, and the helper's folder. Don't hard-code them elsewhere.

## Rules that matter

- **Never write to `~/.claude`.** Transcripts are read-only input.
- **Status logic lives in `sessions.classify()`, and a turn is over when the transcript says so,** through `stop_reason: end_turn` or a `system/turn_duration` entry. Don't use the CLI's `busy` alone: `busy` stays true while a background command the session started is still running.
- **Every server action is a POST from the page.** Keep the Host check, and the Origin plus JSON content-type check, in `server.py` on any new endpoint. `tests/test_server.py` checks them.
- **Phone access goes through `tailscale serve` only, never Funnel, and the server stays on `127.0.0.1`.** A request from the phone is accepted only with the `remote` setting on, this Mac's tailnet name as the Host, the Mac's own login in `Tailscale-User-Login`, and a device (the last address in `X-Forwarded-For`, which Tailscale adds) that `remote.device_allowed` accepts: a phone or tablet on the same account, this Mac, or one named in `remote_devices` (`remote.Gate`). It may use only the actions in `server.REMOTE_ACTIONS`: anything that acts on the Mac itself stays local. `tests/test_remote.py` checks this; never run `tailscale` from tests.
- **The Claude app link** comes from the newest `bridgeSessionId` in the transcript (`sessions.remote_control_id`), read incrementally. Don't parse it from message text.
- **Anything passed to `osascript` goes in as an argument (`on run argv`),** never pasted into the script text. The same goes for `tmux`: pass ids as separate arguments, never through a shell. Validate ttys, session ids and tmux ids with the regexes in `hosts.py`.
- **`Claude Tab Switcher.app` lives in `~/Library/Application Support/Claude Board`.** `hosts.build_switcher()` builds it from `switcher.applescript` the first time a Terminal tab is opened, or during `--setup`. Rebuilding changes its signature, and macOS then drops its Accessibility permission, so:
  - Only `--setup` rebuilds it, and only when the script's hash (stored in its `Info.plist`) has changed.
  - If you change the AppleScript, note in CHANGELOG.md that people must allow it again.
  - Never rebuild or delete the helper from tests or tools.
- **The UI must stay calm:** no animations, no colour-only signals (every state has a shape), small text at 4.5:1 contrast or better, and light and dark versions of every theme.
- **Notifications:** by default, only for states where a session needs you. Anything chattier goes behind a setting.

## Checking a change

```sh
python3 -m unittest discover -s tests
python3 sessions.py            # real sessions on this machine, classified
python3 server.py --doctor     # sends one test notification
```

The tests also run on GitHub Actions on macOS and Ubuntu, with Python 3.9 and 3.13. Keep them free of anything that needs this Mac: simulate `osascript`, `tmux`, `ps` and `launchctl`.

For UI changes, look at the page in a browser at 1440px and 520px wide, in a light and a dark theme. Use the fictional sessions in `tools/demo.py`: `tools/make_media.py` shows how to load them into the page. Never click **Open** in automated tests (it switches the person's real Terminal tabs), and never POST to `/api/focus`. Simulate them instead. A second server for testing needs its own settings folder (`XDG_CONFIG_HOME`) and port, or it refuses to start.

After a visible change, regenerate the README images with `uv run --with playwright --with pillow python tools/make_media.py`.
