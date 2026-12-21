# Claude Board

**One page for every Claude Code session you have running: what needs you, what's working, and one click to the right tab.**

<p align="center"><img src="media/demo.gif" alt="A session finishes and asks a question. Its card moves to Needs you, a notification appears, and one click opens the right Terminal tab with the question waiting." width="100%"></p>

## Why it exists

Running several Claude Code sessions at once is one of the fastest ways to get a lot done: one fixes a bug, another builds a page, a third migrates a database. But every session spends part of its life waiting for you, for an approval, a choice between two options, or a one-word "yes".

<p align="center"><img src="media/problem.png" alt="A Terminal window with twelve tabs, each running Claude Code. Nothing shows which ones are waiting." width="100%"></p>

With a dozen tabs open, nothing tells you which ones are waiting. You find out by clicking through them, or you don't find out, and a session that finished in five minutes sits idle for an hour because its question scrolled out of sight. **The bottleneck stops being Claude and starts being you noticing.**

Claude Board fixes the noticing:

- **See everything at once.** Every session is a card, sorted into *Needs you*, *Working* and *New reply*. Twelve tabs become one glance.
- **Answer without hunting.** A card shows the actual question: the options, which one Claude suggests, and what happens if you do nothing. You can decide before you even switch.
- **Jump straight there.** One click opens the exact Terminal tab (or iTerm2 tab, WezTerm or kitty pane, or editor window), with the question waiting.
- **Get told, don't check.** A desktop notification arrives when a session needs you, even with the page closed. Clicking it takes you to the tab.

The result: sessions spend less time waiting on you, and you spend less time babysitting tabs.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="media/board-dark.png">
  <img src="media/board-light.png" alt="The board: three sessions need you (two decisions with their options, one approval), one older decision, and three sessions working.">
</picture>

## What you get

- **A board of sessions,** grouped into *Needs you*, *Older, still waiting*, *Working*, *New reply* and *Idle*. It updates every few seconds without losing your place.
- **The decision on the card,** with options, Claude's suggestion and the default. Open a card for the full message.
- **One click to the session** in Terminal, iTerm2, WezTerm, kitty, VS Code, Cursor, the Claude app and more.
- **Desktop notifications** that arrive with the page closed. Clicking one opens that session.
- **Handled and seen.** Clear a decision until the session writes again, so the badge only counts what's new.
- **A colour and emoji per project,** four themes, keyboard shortcuts and a filter.

<p align="center"><img src="media/decision.png" alt="An opened decision card: the question, two options with the suggested one marked, what Claude would do, and what happens if you do nothing." width="85%"></p>

<p align="center"><img src="media/themes.png" alt="The same board in four themes: Paper, Mist, Graphite and Midnight." width="100%"></p>

It runs entirely on your machine. It reads Claude Code's own session list and transcripts, never changes them, and sends nothing anywhere.

## Install

You need:

- **macOS.** On Linux the board and notifications work, but jumping to a tab doesn't.
- **Python 3.9 or newer.** There are no packages to install.
- **Claude Code**, recent enough to have `claude agents`. If in doubt, run `claude update`.
- **Optional:** [terminal-notifier](https://github.com/julienXX/terminal-notifier), so that clicking a notification opens the session.

```sh
brew install terminal-notifier          # optional, but recommended
git clone https://github.com/sushrutkhandelwal/claude-board.git
cd claude-board
python3 server.py --setup               # once
python3 server.py --install             # start it now, and at every login
```

Then open **http://127.0.0.1:47411**.

### What setup does

`--setup` takes about a minute:

1. Checks that Claude Code can list your sessions.
2. Builds *Claude Tab Switcher*, a tiny helper app that switches Terminal tabs. See [Opening the right tab](#opening-the-right-tab).
3. Sends a test notification. If macOS blocks it, setup opens the right page in System Settings.
4. Ends with a checklist: **✓** working, **!** optional, **✗** needs fixing. Each line comes with its fix.

You can run `python3 server.py --doctor` at any time for the same checklist. It changes nothing, and it exits with code 1 if anything needs fixing.

### Running it without the login item

```sh
python3 server.py                       # opens the page in your browser; Ctrl+C to stop
python3 server.py --port 47500 --no-browser
```

### Updating

```sh
git pull
python3 server.py --install             # restarts the login item with the new code
```

### Uninstalling

```sh
python3 server.py --uninstall
rm -rf ~/.config/claude-sessions ~/Library/Caches/claude-sessions
```

Then delete the folder, and remove *Claude Tab Switcher* from System Settings › Privacy & Security › Accessibility.

## Two permissions macOS will ask for

Both are one-off, and both are asked for at the moment they're first needed.

**1. Notifications for terminal-notifier.** Setup triggers this one. Allow it, with the style set to *Banners* or *Alerts*.

**2. Accessibility for Claude Tab Switcher.** The first time you click **Open in Terminal**, macOS asks to let *Claude Tab Switcher* control your computer:
- Choose **Open System Settings**.
- In **Privacy & Security › Accessibility**, switch it on.
- Click **Open** again.

Only this helper gets the permission, not Terminal, so the sessions running in your terminals can't control your screen.

macOS may also ask once whether the app you started the server from may control Terminal. Allow it. To change it later, go to Privacy & Security › Automation.

## Notifications

Choose the kind in the bell menu at the top right of the page:

- **Desktop notifications** (the default) are sent by the server, so they arrive with the page closed. With terminal-notifier installed, clicking one opens the session. Without it, they're plain macOS notifications.
- **Browser notifications** only arrive while the page is open in a tab.

You get one when a session needs a decision or an approval, fails, or finishes with a new reply. Nothing is sent for the tab you're already looking at.

### Not seeing them?

Run `python3 server.py --doctor`. The bell menu on the page gives the same guidance, with buttons that open the right settings.

| What you see | Fix |
|---|---|
| “macOS is blocking terminal-notifier” | System Settings › Notifications › **terminal-notifier**: turn on **Allow notifications**, with style **Banners** or **Alerts**. |
| terminal-notifier isn't in that list | Run `python3 server.py --setup`. It opens terminal-notifier once, so macOS registers it and asks. |
| The test says it was sent, but nothing appears | **Focus** or **Do Not Disturb** is on (Control Center, top right), or the style is set to **None**. |
| Plain notifications don't appear | Without terminal-notifier, macOS shows them on behalf of **Script Editor**. Allow it in System Settings › Notifications. |
| Clicking a notification does nothing | Install terminal-notifier (`brew install terminal-notifier`), then run `python3 server.py --install` to restart. |

## Opening the right tab

**Open in Terminal** first brings the right Terminal window forward. Terminal's scripting can't switch between its own tabs, so *Claude Tab Switcher* then picks the tab from Terminal's **Window** menu.

Other apps:
- **iTerm2:** switches to the exact tab on its own.
- **WezTerm:** switches to the exact pane.
- **kitty:** switches to the exact pane once you set `allow_remote_control yes`.
- **VS Code, Cursor, Windsurf, the Claude app, JetBrains IDEs:** brought to the front. The page names the project whose terminal panel holds the session.
- **tmux:** can't be switched to from outside, and the card says so.

## Using the board

| Key | Action |
|---|---|
| `j` / `k` | Move between cards |
| `Enter` | Open the session |
| `Space` | Show or hide its last message |
| `e` | Mark handled (*Needs you*) or seen (*New reply*) |
| `l` | Colour and emoji for this project |
| `/` | Filter |

- **Handled** hides a decision until that session writes something new.
- **Decisions waiting more than a day** move to *Older, still waiting*. They stay visible but don't count in the tab's badge.
- **Labels:** a colour tints the top of a project's cards, and an emoji goes before the title and into its notifications.
- **Themes:** the half-circle button switches between Auto, Paper, Mist, Graphite and Midnight.

## How it decides what needs you

| State | When |
|---|---|
| **Working** | Claude is mid-turn. A finished turn that left a command running, such as a dev server, counts as finished, with a note. |
| **Decision needed** | Claude asked with its question tool, or proposed a plan to approve. Also when its reply ends with a question, or matches one of your decision patterns (see Settings). |
| **Needs approval** | Claude Code is waiting for you to allow a tool. |
| **New reply** | A finished turn you haven't opened or marked seen. |

## Settings

These are optional. Put them in `~/.config/claude-sessions/config.json`:

```json
{
  "port": 47411,
  "mac_notifications": true,
  "decision_patterns": ["^\\W{0,8}NEED YOUR CALL\\b", "^\\W{0,8}Waiting on you\\b"],
  "questions_are_decisions": true
}
```

`decision_patterns` are regular expressions, matched line by line against Claude's last reply and ignoring case. Use them if your CLAUDE.md asks Claude to flag decisions in a particular way. Project labels are stored next to the settings, in `labels.json`.

## Privacy and security

- **Local only:** the server listens on `127.0.0.1` and answers only requests addressed to that name, so other websites can't read it.
- **Actions only from its own page:** focusing a tab, changing labels and the like require the page's origin and a JSON request.
- **Read-only:** it reads `claude agents --json` and `~/.claude/projects/*.jsonl`, and never writes to either.

## For coding agents

These are instructions for a coding agent, such as Claude Code or Codex, that has been asked to install Claude Board for someone. Follow them in order, ask the person only the questions marked **Ask**, and report back in plain words.

**Ground rules**

- **Permissions are the person's to grant.** Never try to change Accessibility, Automation or Notification permissions yourself, and never edit the TCC database. When a check needs one, tell the person exactly what to click. You may open the settings page for them with the commands below.
- **Read-only:** don't touch `~/.claude` or any session's transcript. Claude Board only reads them.
- **Don't run `--install` without a yes.** It adds a login item.
- **Don't leave the server under your own process.** Background processes started by an agent usually die when the agent's session ends. Use `--install`, or ask the person to run `python3 server.py` in their own terminal.
- **Don't rebuild the helper.** Never delete or rebuild `Claude Tab Switcher.app` once the person has allowed it. A rebuilt helper loses its Accessibility permission.

**Steps**

1. **Check the basics.**
   ```sh
   sw_vers -productVersion        # macOS; on Linux, tab switching is unavailable (say so)
   python3 --version              # 3.9+
   claude --version && claude agents --json | head -c 300
   ```
   If `claude agents` fails, run `claude update` and try again.

2. **Get the code.**
   ```sh
   git clone https://github.com/sushrutkhandelwal/claude-board.git ~/claude-board && cd ~/claude-board
   ```
   **Ask** where they keep projects if `~/claude-board` isn't a good place.

3. **Ask:** *"Do you want clicking a notification to open the session? That needs a small free tool, terminal-notifier, from Homebrew."* If yes: `brew install terminal-notifier`.

4. **Run setup and read the checklist.**
   ```sh
   python3 server.py --setup
   ```
   Every **✗** line has its fix printed under it.
   - **"macOS is blocking terminal-notifier":** setup has already opened System Settings. Tell the person to turn on *Allow notifications* for terminal-notifier, with style *Banners*.
   - **Claude Code problems:** run `claude update`.
   - **"Something else is using port 47411":** add `--port 47500` to every command from here on.

   Then run `python3 server.py --doctor` and repeat until there are no ✗ lines.

5. **Ask:** *"Start Claude Board automatically when you log in?"*
   - If yes: `python3 server.py --install`.
   - If no: tell them to run `cd ~/claude-board && python3 server.py` in a terminal of their own whenever they want it.

6. **Check it's up, and show it.**
   ```sh
   curl -s http://127.0.0.1:47411/api/sessions | head -c 200
   open http://127.0.0.1:47411
   ```

7. **Tell the person about the last permission.** The first time they click **Open in Terminal** on a card, macOS asks to allow *Claude Tab Switcher*. They should choose *Open System Settings*, switch it on under *Accessibility*, then click **Open** again.

Useful while helping:

```sh
python3 sessions.py                                  # every session and how it was classified
tail -50 ~/Library/Logs/claude-sessions.log          # server log, when installed as a login item
open "x-apple.systempreferences:com.apple.Notifications-Settings.extension?id=fr.julienxx.oss.terminal-notifier"
open "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"
```

## Development

There are no dependencies and no build step: the server is the Python standard library and the page is one HTML file.

```sh
python3 -m unittest discover -s tests   # status detection, app detection, labels, setup guidance
python3 sessions.py                     # print every session and how it was classified
python3 server.py --doctor              # end-to-end check on this machine
```

| File | What it does |
|---|---|
| `sessions.py` | Lists sessions, reads transcripts, decides each status |
| `hosts.py` | Finds the app each session runs in and switches to it; builds the tab switcher |
| `notify.py` | Desktop notifications, with fallbacks |
| `doctor.py` | `--setup` and `--doctor` |
| `config.py` | Settings and project labels |
| `server.py` | The local web server, login item install |
| `index.html` | The page |
| `switcher.applescript` | Source of the tab switcher helper |
| `tools/make_media.py`, `tools/demo.py` | The README images and animation, made from fictional sessions: `uv run --with playwright --with pillow python tools/make_media.py` |
| `tools/make_sample.py` | A static copy of the page with your current sessions, for design work. It contains real session text, so it's written to the ignored `docs/` folder. |

See [AGENTS.md](AGENTS.md) for notes on working on the code.

## License

[MIT](LICENSE).
