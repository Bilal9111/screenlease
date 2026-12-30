# ScreenLease

Lets AI agents (Claude Code, Codex, anything that can run a command) test on
your Mac's screen while you are away, and keeps them off it while you are there.

You click a menu bar button when you leave and again when you come back. Agents
take a short "lease" on the screen before each test and release it afterwards.

- **You are away:** one agent at a time can take the screen. The Mac and display
  are kept awake.
- **You come back:** no new test can start. A test already running may finish,
  and an alert tells you it is still going. You get a notification when it ends.
- **An agent crashes or forgets:** its lease expires after 10 minutes.

## Set up

Needs macOS and the Xcode command line tools.

```bash
./build.sh
```

```bash
open build/ScreenLease.app
```

Then tell your agents about it:

```bash
./install.py
```

This adds instructions to `~/.claude/CLAUDE.md` and `~/.codex/AGENTS.md`, and a
Claude Code hook. `./install.py --uninstall` removes them. For any other agent,
paste `AGENT_INSTRUCTIONS.md` into its instructions and replace `{{CLI}}` with
the path to `screenlease.py`.

To have the button after a restart, add `build/ScreenLease.app` under System
Settings > General > Login Items.

## Commands

| Command | What it does |
| --- | --- |
| `screenlease.py status` | Is the screen free? Exit 0 yes, 3 no |
| `screenlease.py away` / `back` | Same as the button |
| `screenlease.py acquire --agent NAME --task TEXT [--wait]` | Take the screen |
| `screenlease.py renew ID` | Keep it; says if you are back |
| `screenlease.py release ID` | The test is done |
| `screenlease.py run --agent NAME -- COMMAND` | Take, run, release |

## Limits

- This is cooperation, not a lock. Agents follow it because they are told to.
  The hook enforces it only for Claude Code's full-screen computer-use tools:
  without a lease they are refused while you are away, and need your approval
  while you are here. Shell commands and other agents are not enforced.
- Leave the Mac **unlocked** when you go. A locked screen cannot be tested, so
  no lease is given. An unlocked Mac is open to anyone who walks up to it.
- It does not notice by itself that you are back. Press the button.

## Tests

```bash
python3 -m unittest discover -s tests
```
