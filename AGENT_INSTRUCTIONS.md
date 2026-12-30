## Testing on this Mac's screen (ScreenLease)

The user shares this Mac's screen with agents. You need a lease before anything
that takes over the screen, mouse or keyboard of the Mac itself: full-screen
computer control, UI tests that click or type, apps or simulators that open
windows for a test, AppleScript UI scripting, screenshots of the desktop. Work
in a virtual machine, headless tests and background-only tools need no lease.

Tool: `"{{CLI}}"`

1. Before each test: `"{{CLI}}" acquire --agent <your name> --task "<what you test>"`.
   It prints a lease id. Exit code 3 means the screen is not yours: do not use
   it. Test in a virtual machine instead, or add `--wait` (in the background) to
   wait for your turn.
2. During a long test, between steps: `"{{CLI}}" renew <id>`. A lease expires
   after 10 minutes without renewal (`--ttl` allows up to 60). If `renew` says
   the user is back, finish the current test, release, and start nothing new on
   the screen. If `renew` fails, stop using the screen.
3. As soon as the test ends, pass or fail: `"{{CLI}}" release <id>`.

For a single command, `"{{CLI}}" run --agent <your name> -- <command>` does all
three steps.

Never run `away`, `back` or `toggle`, and never edit ScreenLease's files: only
the user says whether they are at the Mac.
