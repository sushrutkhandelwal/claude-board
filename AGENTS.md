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

## Rules that matter

- **Never write to `~/.claude`.** Transcripts are read-only input.
- **Status logic lives in `sessions.classify()`, and a turn is over when the transcript says so,** through `stop_reason: end_turn` or a `system/turn_duration` entry. Don't use the CLI's `busy` alone: `busy` stays true while a background command the session started is still running.
- **Every server action is a POST from the page.** Keep the Host check, and the Origin plus JSON content-type check, in `server.py` on any new endpoint.
- **Anything passed to `osascript` goes in as an argument (`on run argv`),** never pasted into the script text. Validate ttys and session IDs with the regexes in `hosts.py`.
- **`Claude Tab Switcher.app` is built from `switcher.applescript` by `hosts.build_switcher()` only when missing.** Rebuilding changes its signature, and macOS then drops its Accessibility permission. If you change the AppleScript, existing users must rebuild and re-allow it, so say so in the change.
- **The UI must stay calm:** no animations, no colour-only signals (every state has a shape), small text at 4.5:1 contrast or better, and light and dark versions of every theme.

## Checking a change

```sh
python3 -m unittest discover -s tests
python3 sessions.py            # real sessions on this machine, classified
python3 server.py --doctor
```

For UI changes, look at the page in a browser at 1440px and 520px wide, in a light and a dark theme. Never click **Open** in automated tests (it switches the person's real Terminal tabs), and never POST to `/api/focus`. Mock them instead.
