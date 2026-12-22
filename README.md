# Claude Board

**One page for every Claude Code session you have running: what needs you, what's working, and one click to the right tab.**

<p align="center"><img src="media/demo.gif" alt="A session finishes and asks a question. Its card moves to Needs you, a notification appears, and one click opens the right Terminal tab with the question waiting." width="100%"></p>

## Why it exists

Running several Claude Code sessions at once is one of the fastest ways to get a lot done: one fixes a bug, another builds a page, a third migrates a database. But every session spends part of its life waiting for you, for an approval, a choice between two options, or a one-word "yes".

<p align="center"><img src="media/problem.png" alt="A Terminal window with twelve tabs, each running Claude Code. Nothing shows which ones are waiting." width="100%"></p>

With a dozen tabs open, nothing tells you which ones are waiting. You find out by clicking through them, or you don't find out, and a session that finished in five minutes sits idle for an hour because its question scrolled out of sight. **The bottleneck stops being Claude and starts being you noticing.**

Claude Board fixes the noticing:

- **See everything at once.** Every session is a card in a lane: *Needs you*, *Working*, *New reply*. Twelve tabs become one glance.
- **Answer without hunting.** A card shows the actual question and its options, so you can decide before you even switch.
- **Jump straight there.** One click opens the exact tab in Terminal, iTerm2, WezTerm, kitty or tmux, or brings your editor forward, with the question waiting.
- **Get told, don't check.** A desktop notification arrives when a session needs you, even with the page closed. Clicking it takes you to the tab.

The result: sessions spend less time waiting on you, and you spend less time babysitting tabs.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="media/board-dark.png">
  <img src="media/board-light.png" alt="The board in lanes, left to right: sessions that need you with their questions and options, an older decision, the sessions working, and a new reply.">
</picture>

### How it compares

Claude Code has its own ways to keep track of sessions, and so do other apps. Claude Board is for one situation: you run several Claude Code sessions in the terminals and editors you already use, and you want them to stay there.

| | What it shows | Tells you a session needs you | Answer from it | What it asks of you |
|---|---|---|---|---|
| **Agent view** (`claude agents`, a research preview in Claude Code) | Background sessions. A terminal tab appears once you run `/bg` in it | Yes, with the question. Notifies while agent view is open | Yes, from its panel. For a permission prompt, you attach to the session | Run your sessions in the background |
| **The Claude app** (desktop, web, phone) | Sessions started in the app, plus terminal sessions with Remote Control on | Its session list shows status, and the phone can get push alerts | Yes | Start sessions there, or turn on Remote Control |
| **[herdr](https://herdr.dev)** | Every agent running inside herdr: Claude Code, Codex and others | Yes, for agents that report their state | Yes, in herdr or from its phone app | Run your agents in herdr's terminals instead of your own |
| **Claude Board** | Every Claude Code session on your Mac: terminal tabs, editor terminals, tmux and background sessions | Yes, with the question and its options, a plan's first lines, or the exact command. Notifies with the page closed | No, on purpose. One click opens the session's own tab | Nothing. No hooks and no changes to your Claude settings |

Which to pick:

- **Agent view,** if you're happy to run sessions in the background and answer them from one terminal.
- **herdr,** if you'll move your agents into a new terminal app, especially to run several kinds of agent or answer from your phone.
- **Claude Board,** if you want to keep Terminal, iTerm2, VS Code or tmux exactly as they are, and see every session on one page.

They also combine. Claude Board is built on `claude agents --json`, which lists every session, including the terminal tabs that agent view leaves out until you background them. Because it only reads what Claude Code already writes, sessions that were running before you started it show up too.

Claude Board is a community project, not made by or affiliated with Anthropic. It runs entirely on your machine, reads Claude Code's session list and transcripts without changing them, sends nothing anywhere, and uses none of your Claude usage.

## What you get

- **A board of sessions** in lanes, left to right: *Needs you*, *Older, still waiting*, *Working*, *New reply* and *Idle*. It updates every few seconds without losing your place.
- **The question on the card:** Claude's options when it asks with its question tool, the first lines of a plan waiting for approval, the command it wants to run. With the [optional CLAUDE.md snippet](#better-decision-cards), also which option Claude suggests and what happens if you do nothing.
- **One click to the session** in Terminal, iTerm2, WezTerm, kitty and tmux. VS Code, Cursor, the Claude app and other apps are brought to the front.
- **Notifications that arrive with the page closed,** only when a session needs you unless you ask for more. Clicking one opens that session. Mute any session that's too chatty.
- **On your phone too,** through Tailscale, with each card opening its session in the Claude app. [Optional](#on-your-phone).
- **Handled and seen.** Clear a decision until the session writes again, so the badge only counts what's new.
- **A colour and emoji per project,** four themes, keyboard shortcuts and a filter.

<p align="center"><img src="media/decision.png" alt="An opened decision card: the question, two options with the suggested one marked, what Claude would do, and what happens if you do nothing." width="85%"></p>

<p align="center"><img src="media/themes.png" alt="The same board in four themes: Paper, Mist, Graphite and Midnight." width="100%"></p>

## Install

You need:

- **macOS.** On Linux the board and notifications should work, but jumping to a tab doesn't, and it's less tested. Windows isn't supported.
- **Python 3.9 or newer.** The one that comes with Apple's Command Line Tools is fine. There are no packages to install.
- **Claude Code with `claude agents`.** Version 2.1.316 and later are known to work. If in doubt, run `claude update`.
- **Optional:** [terminal-notifier](https://github.com/julienXX/terminal-notifier), so that clicking a notification opens the session.

```sh
brew install terminal-notifier          # optional, but recommended
git clone https://github.com/sushrutkhandelwal/claude-board.git ~/claude-board
cd ~/claude-board
python3 server.py --setup               # once
python3 server.py --install             # start it now, and at every login
```

Then open **http://127.0.0.1:47411**.

Clone it somewhere other than Desktop, Documents or Downloads. macOS keeps background programs out of those folders, so the login item can't start from there.

### What setup does

`--setup` takes about a minute:

1. Checks that Claude Code can list your sessions.
2. If you use Terminal.app, builds *Claude Tab Switcher*, a tiny helper app that switches Terminal tabs. See [Opening the right tab](#opening-the-right-tab).
3. Sends a test notification. If macOS blocks it, setup opens the right page in System Settings.
4. Ends with a checklist: **✓** working, **!** optional, **✗** needs fixing. Each line comes with its fix.

You can run `python3 server.py --doctor` at any time for the same checklist. It sends one test notification and changes nothing else, and it exits with code 1 if anything needs fixing. `python3 server.py --version` prints the version.

### Running it without the login item

```sh
python3 server.py                       # opens the page in your browser; Ctrl+C to stop
python3 server.py --port 47500 --no-browser
```

### Updating

```sh
git pull
python3 server.py --setup               # rebuilds the tab switcher if it changed
python3 server.py --install             # restarts the login item with the new code
```

If setup rebuilds the tab switcher, macOS asks you to allow it again the next time you open a Terminal tab. See [CHANGELOG.md](CHANGELOG.md) for what changed.

### Uninstalling

```sh
python3 server.py --uninstall
rm -rf ~/.config/claude-board ~/Library/Caches/claude-board ~/Library/Logs/claude-board.log \
       "$HOME/Library/Application Support/Claude Board"
```

Then delete the folder, and remove *Claude Tab Switcher* from System Settings › Privacy & Security › Accessibility.

## What macOS will ask, in order

Each is asked once, at the moment it's first needed.

1. **Notifications for terminal-notifier,** during setup. Allow it, with the style set to *Banners* or *Alerts*.
2. **"Python" wants to control "Terminal",** the first time Claude Board talks to Terminal: when you click **Open in Terminal**, or when the login item starts. Choose **Allow**. To change it later: Privacy & Security › Automation. iTerm2 users get the same question about iTerm2.
3. **Accessibility for Claude Tab Switcher,** Terminal.app users only, the first time you click **Open in Terminal**:
   - Choose **Open System Settings**.
   - In **Privacy & Security › Accessibility**, switch on *Claude Tab Switcher*.
   - Click **Open** again. Until it's allowed, the card says so.

The Accessibility permission goes to the helper alone, not to Terminal, and the helper lives in `~/Library/Application Support/Claude Board`, outside the project folder. As with any app you give that permission to, a program running as you could replace it, so treat it like one.

## Notifications

By default you get one whenever a session needs you: a decision, a question, an approval, or a failure. In the bell menu at the top right of the page you can also choose:

- **Also when a session finishes a reply,** off by default.
- **Play a sound,** on by default.
- **Mute** on a card (or `m`) silences that one session until it ends.

Nothing is sent for the tab you're already looking at.

There are two ways to receive them, also chosen in the bell menu:

- **Desktop notifications** (the default) are sent by the server, so they arrive with the page closed. With terminal-notifier installed, clicking one opens the session. Without it, they're plain macOS notifications.
- **Browser notifications** only arrive while the page is open in a tab.

If you also get Claude Code's own notifications for the same events, turn those off in Claude Code's `/config`, so each one arrives once.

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

| Where the session runs | What **Open** does |
|---|---|
| Terminal | Switches to the exact tab, with the help of *Claude Tab Switcher* (Terminal's scripting can't switch between its own tabs, so the helper picks the tab from Terminal's **Window** menu) |
| iTerm2 | Switches to the exact tab |
| WezTerm | Switches to the exact pane |
| kitty | Switches to the exact window, once you set `allow_remote_control yes` |
| tmux | Selects the session's pane, then switches to the Terminal or iTerm2 tab that's showing tmux |
| VS Code, Cursor, Windsurf, VSCodium, Zed, JetBrains IDEs | Brings the app forward, and the page names the project whose terminal panel holds the session. Set `editor_opens_folder` to bring that project's window forward |
| Ghostty, Warp, Alacritty, Hyper, Tabby, the Claude app | Brings the app forward. These have no way to pick a tab from outside |
| Background sessions | **Attach** runs `claude attach` in a new window of the terminal you use, or switches to the one already attached |
| zellij, screen, SSH | Not supported. A session on another machine doesn't show up at all |

If Open can't do everything, the card says what it did instead: for example, when two Terminal tabs have the same title.

## On your phone

The board can open on your phone too, from anywhere, through [Tailscale](https://tailscale.com). Only your own phones and tablets can open it, and nothing is opened to the internet. Tapping a card opens that session in the Claude app, where you can answer it.

<p align="center"><img src="media/phone.png" alt="The board on a phone: a decision card with its question and options, and an Open in Claude app button." width="320"></p>

1. Install Tailscale on the Mac and on your phone, and sign in to both with the same account.
2. Run `python3 server.py --remote`. The first time, Tailscale may show a link to turn on HTTPS for your tailnet: open it and approve. Then it prints the board's address, such as `https://your-mac.your-tailnet.ts.net:47411/`.
3. Open that address on your phone, and add it to your home screen.

What to know:

- **Open in Claude app** needs Remote Control on for that session. To turn it on for every session, run `/config` in Claude Code and turn on **Enable Remote Control for all sessions**. A card whose session doesn't have it says *Not on your phone*.
- **The Claude app** opens these links when it's installed. On Android, if one opens in the browser instead, turn on **Open supported links** under Settings → Apps → Claude → Open by default.
- **Alerts on your phone** come from Claude Code itself, not from Claude Board: run `/config` and turn on **Push when actions required**.
- **Who can open it:** iPhones, iPads and Android devices signed in to your Tailscale account, and nothing else. Another computer on your account, such as a laptop or a server, is refused and told how to get in: add its Tailscale name to `remote_devices` in your settings.
- **From the phone** you see everything, and can label, mute and mark handled. Opening a Terminal tab, notification settings and test notifications only work on the Mac.
- **Your Mac has to be awake.** While it sleeps, the board and your sessions pause.
- **If you turn Remote Control off** in a session, its card keeps the link until the session ends, and the Claude app then shows it as offline.
- **To stop sharing:** `python3 server.py --remote off`.

## Using the board

| Key | Action |
|---|---|
| `j` / `k` | Move between cards |
| `Enter` | Open the session |
| `Space` | Show or hide its details or last message |
| `e` | Mark handled (*Needs you*) or seen (*New reply*) |
| `m` | Mute or unmute its notifications |
| `l` | Colour and emoji for this project |
| `/` | Filter |

- **Handled** hides a decision until that session writes something new.
- **Decisions waiting more than a day** move to *Older, still waiting*. They stay visible but don't count in the tab's badge.
- **Labels:** a colour tints the top of a project's cards, and an emoji goes before the title and into its notifications.
- **Themes:** the half-circle button switches between Auto, Paper, Mist, Graphite and Midnight.
- **Layout:** the sections sit side by side, left to right, as lanes of cards. The lanes button beside the theme button stacks them one under another instead. Below 960px wide they always stack.
- **Sessions in temporary folders** (`/tmp`, `/var/folders`), such as throwaway sessions that scripts start, aren't shown. The header says how many are hidden; see `hide_folders` under [Settings](#settings).

## How it decides what needs you

| State | When |
|---|---|
| **Working** | Claude is mid-turn. The card shows what it's doing now and for how long. A finished turn that left a command running, such as a dev server, counts as finished, with a note. |
| **Decision needed** | Claude asked with its question tool, or proposed a plan to approve. Also when its reply contains a NEED YOUR CALL block or matches one of your decision patterns (see Settings). |
| **Question** | Claude's reply ends with a question, such as "Should I commit these changes?". |
| **Needs approval** | Claude Code is waiting for you to allow a tool. The card shows the command or file. |
| **Failed** | A background session stopped with an error. |
| **New reply** | A finished turn you haven't opened or marked seen. |

## Better decision cards

When Claude asks with its question tool, the card already shows the options. For decisions it writes in plain text, add this to your `CLAUDE.md` (in `~/.claude/CLAUDE.md` for every project), and the card shows the options, marks the one Claude suggests, and says what happens if you do nothing:

```markdown
## Decisions
When you need a decision from me, end your message with a block like this:

---
**⚠️ NEED YOUR CALL — <the question, in a few words>**

**What's going on:** one or two sentences, in plain words.

**Your options:**
- **Option A** — what happens if I pick it
- **Option B** — what happens if I pick it

**What I'd do:** one option, and the main reason.

**If you do nothing:** what happens by default.
---
```

## Settings

These are optional. Put them in `~/.config/claude-board/config.json`:

```json
{
  "port": 47411,
  "mac_notifications": true,
  "notify_replies": false,
  "notify_sound": true,
  "decision_patterns": ["^\\W{0,8}NEED YOUR CALL\\b", "^\\W{0,8}Waiting on you\\b"],
  "questions_are_decisions": true,
  "hide_folders": ["/tmp", "/private/tmp", "/var/folders", "/private/var/folders"],
  "editor_opens_folder": false,
  "remote": false,
  "remote_devices": []
}
```

- `decision_patterns` are regular expressions, matched line by line against Claude's last reply and ignoring case. Use them if your CLAUDE.md asks Claude to flag decisions in your own way.
- `questions_are_decisions: false` stops replies that end in a question from counting as waiting for you.
- `hide_folders` lists folders whose sessions aren't shown, including folders inside them. `~` works. Use `[]` to show everything.
- `editor_opens_folder` passes the project folder to VS Code, Cursor and the like, which brings that project's window forward (and opens one if it isn't open).
- `remote` lets your phones and tablets open the board through Tailscale. `--remote` turns it on and sets up Tailscale, and `--remote off` undoes both. See [On your phone](#on-your-phone).
- `remote_devices` lists other devices on your Tailscale account that may open it too, by their Tailscale name, for example `["work-laptop"]`.

Project labels and muted sessions are stored next to the settings, in `labels.json` and `muted.json`.

## When the board is empty or stuck

- **"Can't list your Claude Code sessions"** comes with the reason. Usually Claude Code is too old to have `claude agents`: run `claude update`.
- **"No Claude Code sessions are running"** while some are: check that `claude agents` lists them in a terminal. Sessions in temporary folders are hidden on purpose, and the header counts them.
- **Nothing loads:** run `python3 server.py --doctor`. When Claude Board runs as a login item, its log is `~/Library/Logs/claude-board.log`.

## Privacy and security

- **Local only:** the server listens on `127.0.0.1` and answers only requests addressed to that name, so websites you visit can't read it.
- **On your phone, only your phones and tablets:** with `--remote`, Tailscale passes requests from your tailnet to the server, saying which account and which device sent each one. The server answers only when the address is this Mac's tailnet name, the account is the Mac's own, and the device is one of that account's phones or tablets, or one you named in `remote_devices`. So a server or virtual machine signed in with your account can't read it. Any app on an allowed phone could, the same way it could reach anything else on your tailnet. Never use Tailscale Funnel for it, which would put the board on the internet. `--doctor` fails if Funnel is on.
- **Actions only from its own page:** focusing a tab, changing labels and the like require the page's origin and a JSON request.
- **Read-only:** it reads `claude agents --json` and `~/.claude/projects/*/*.jsonl`, and never writes to either.
- **Other programs on this Mac** can read the page, including your sessions' last messages, the same way they could read the transcripts in `~/.claude` directly. If other people have accounts on your Mac, they can read it too, since nothing asks for a password.

## For coding agents

These are instructions for a coding agent, such as Claude Code or Codex, that has been asked to install Claude Board for someone. Follow them in order, ask the person only the questions marked **Ask**, and report back in plain words.

**Ground rules**

- **Permissions are the person's to grant.** Never try to change Accessibility, Automation or Notification permissions yourself, and never edit the TCC database. When a check needs one, tell the person exactly what to click. You may open the settings page for them with the commands below.
- **Read-only:** don't touch `~/.claude` or any session's transcript. Claude Board only reads them.
- **Don't run `--install` without a yes.** It adds a login item.
- **Don't leave the server under your own process.** Background processes started by an agent usually die when the agent's session ends. Use `--install`, or ask the person to run `python3 server.py` in their own terminal.
- **Don't rebuild the helper.** Never delete or rebuild `~/Library/Application Support/Claude Board/Claude Tab Switcher.app` yourself. A rebuilt helper loses its Accessibility permission. `--setup` rebuilds it only when its script has changed.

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
   **Ask** where they keep projects if `~/claude-board` isn't a good place. Don't use Desktop, Documents or Downloads.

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
   - If yes: `python3 server.py --install`. It waits until the server answers, and prints the log if it doesn't.
   - If no: tell them to run `cd ~/claude-board && python3 server.py` in a terminal of their own whenever they want it.

6. **Check it's up, and show it.**
   ```sh
   curl -s http://127.0.0.1:47411/api/sessions | head -c 200
   open http://127.0.0.1:47411
   ```

7. **Tell the person what macOS will ask** the first time they click **Open in Terminal** on a card: to let Python control Terminal (choose *Allow*), and to allow *Claude Tab Switcher* under *Accessibility* (choose *Open System Settings*, switch it on, then click **Open** again).

Useful while helping:

```sh
python3 sessions.py                                  # every session and how it was classified
tail -50 ~/Library/Logs/claude-board.log             # server log, when installed as a login item
open "x-apple.systempreferences:com.apple.Notifications-Settings.extension?id=fr.julienxx.oss.terminal-notifier"
open "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"
```

## Development

There are no dependencies and no build step: the server is the Python standard library and the page is one HTML file.

```sh
python3 -m unittest discover -s tests   # status detection, the server's checks, notifications, setup guidance
python3 sessions.py                     # print every session and how it was classified
python3 server.py --doctor              # end-to-end check on this machine
```

The tests also run on every push, on macOS and Linux with Python 3.9 and 3.13.

| File | What it does |
|---|---|
| `sessions.py` | Lists sessions, reads transcripts, decides each status |
| `hosts.py` | Finds the app each session runs in and switches to it; builds the tab switcher |
| `notify.py` | Desktop notifications, with fallbacks |
| `doctor.py` | `--setup` and `--doctor` |
| `config.py` | Settings, labels, muted sessions, and where Claude Board keeps its files |
| `server.py` | The local web server, login item install |
| `index.html` | The page |
| `switcher.applescript` | Source of the tab switcher helper |
| `tools/make_media.py`, `tools/demo.py` | The README images and animation, made from fictional sessions: `uv run --with playwright --with pillow python tools/make_media.py` |
| `tools/make_sample.py` | A static copy of the page with your current sessions, for design work. It contains real session text, so it's written to the ignored `docs/` folder. |

See [AGENTS.md](AGENTS.md) for notes on working on the code, and [CHANGELOG.md](CHANGELOG.md) for what changed.

## License

[MIT](LICENSE).
