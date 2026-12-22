# Changelog

## 0.4.0

- **On your phone:** `python3 server.py --remote` shares the board with your phones and tablets through Tailscale, over HTTPS, wherever you are. The server checks this Mac's tailnet name, the account, and the device: iPhones, iPads and Android devices on your account get in, and other computers on it only if you name them in the new `remote_devices` setting. `--remote off` stops it, and `--doctor` checks it, including that Tailscale Funnel is off.
- **Open in Claude app:** on the phone, a card opens its session in the Claude app when Remote Control is on for that session. On the Mac, a session's details link to the same page on claude.ai.
- **Add to Home screen:** the board has an icon and a name, and opens in its own window.
- **Touch screens:** card buttons are at least 44 pixels tall.
- **Comparison:** the README compares Claude Board fairly with agent view, the Claude app and herdr.

## 0.3.0

A redesign of the page. Nothing you can do on it changed.

- **One meaning per colour:** amber means a person is needed (a decision, a question, an approval), cool blue means a machine is working or measuring, red means something failed. A card that needs you has an amber frame, and its state is a small tinted chip with its shape.
- **Counts in pills:** every section's count sits in a pill tinted by its meaning: amber for *Needs you* (grey when nothing does), blue for *Working* and *New reply*, grey for the rest.
- **Cards are hairline panels** on a stepped background, with no floating shadows. The full message and commands sit in a deeper well, and anything measured (ages, how long a session has worked, commands, file names) is in a monospaced face.
- **The top bar is one panel** holding the name, the last scan, the filter and the two menus, and it stays at the top while you scroll.
- **New colourways for all four themes:** Paper (warm light), Mist (cool light), Graphite (neutral dark, the night default) and Midnight (deep blue dark), each checked for readable contrast.
- **Lanes, by default:** the sections sit side by side, left to right, each a column of cards, on windows 960px wide or more. The lanes button in the top bar stacks them one under another instead, and your choice is remembered.
- **Cards pack by height,** so a tall decision no longer leaves its row's other columns empty, and a card's three actions fit on one line.
- **Phones:** the filter, theme and bell share one row, and the menus span the screen.

## 0.2.0

**If you're updating from 0.1:** run `python3 server.py --setup`, then `python3 server.py --install` if you use the login item. The tab switcher moves out of the project folder and is rebuilt, so macOS asks you to allow *Claude Tab Switcher* under Accessibility once more, the next time you open a Terminal tab. Your settings and labels are copied over to the new folder automatically. You can then delete the old `Claude Tab Switcher.app` from the project folder and remove its old Accessibility entry.

### Decision cards
- **Options for everyone:** when Claude asks with its question tool, the card lists the options. Before, it showed only the question.
- **Plans:** a plan waiting for approval shows its first lines.
- **Questions:** a reply that just ends with a question is now a *Question* (with a **?** shape), not a red *Decision needed*.
- **Approvals:** the card says what Claude wants to do, for example "Wants to run `npm test`", instead of "permission prompt".
- **Opening a card:** it opens where it is, without jumping to a full-width row, and doesn't repeat the decision.

### Opening the right tab
- **tmux:** selects the session's pane, then switches to the Terminal or iTerm2 tab that's showing tmux.
- **Reporting:** the tab switcher reports what happened, so the card says when two tabs have the same title, or when macOS hasn't allowed it yet.
- **Background sessions:** **Attach** switches to the window where the session is already attached, instead of opening a new window every time, and uses iTerm2 if that's where your sessions run.
- **Editors:** the new `editor_opens_folder` setting brings the right project window forward in VS Code, Cursor and the like.
- **The tab switcher:** it's built only for Terminal.app users, the first time it's needed. It lives in `~/Library/Application Support/Claude Board`, and is rebuilt by `--setup` when its script changes.

### Notifications
- **By default, only when a session needs you:** a decision, a question, an approval or a failure. Finished replies are a switch in the bell menu.
- **Sound:** a switch in the bell menu.
- **Mute:** silences one session until it ends (a link on its card, or `m`).
- **One copy at a time:** a second copy of the server refuses to start, so notifications don't arrive twice.

### The board
- **Section headings** carry their state's shape, line up, and stay visible while you scroll.
- **Working cards** show what Claude is doing now and how long it has been working, with a small **Open** in place of the row of buttons. Idle cards are compact and quieter too.
- **Older, still waiting** starts collapsed when it holds more than two items.
- **Labels:** every card has the same header whether or not it has one. Project colours are softer in the dark themes, and the picker has ten distinct colours (old colours map to the nearest one).
- **Temporary folders:** sessions in `/tmp` and `/var/folders`, such as throwaway sessions started by scripts, are hidden (the `hide_folders` setting), and the header counts them.
- **Problems are visible:** if `claude agents` fails, the page says why instead of showing an empty board.
- **Smaller fixes:**
  - The theme menu no longer runs off the screen in a narrow window.
  - The filter has a quiet clear button.
  - "Mark handled" is spelled out.
  - Times read "9 hr ago" and "yesterday".
  - Nothing animates.

### Setup and running
- **`--doctor`** checks that the login item is actually running and answering, and shows the last lines of its log if not.
- **`--install`** warns about Desktop, Documents and Downloads, which macOS keeps background programs out of. It waits until the server answers, and writes the login file safely whatever the folder is called.
- **`--version`** prints the version.
- **New names:** files now live under the `claude-board` name: `~/.config/claude-board`, `~/Library/Caches/claude-board`, `~/Library/Logs/claude-board.log`, and the login item `local.claude-board`.
- **Log:** the server logs each notification it sends, and each failed tab switch.
- **Localhost:** `localhost` redirects to `127.0.0.1`, so what you mark handled or seen is kept in one place.

## 0.1.0

First release: the board, desktop notifications, jumping to Terminal, iTerm2, WezTerm and kitty tabs, labels, themes, `--setup` and `--doctor`.
