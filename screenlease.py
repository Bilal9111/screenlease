#!/usr/bin/env python3
"""ScreenLease: tells AI agents when they may use this Mac's screen.

The user marks themself "away" or "here". An agent takes a lease before it
drives the screen and releases it when the test is done. One lease at a time.
"""
import argparse
import contextlib
import fcntl
import json
import os
import plistlib
import shlex
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path

SCRIPT = Path(__file__).resolve()
STATE_DIR = Path(os.environ.get("SCREENLEASE_STATE_DIR") or SCRIPT.parent / "state")
DEFAULT_TTL = 10  # minutes without a renewal before a lease is dropped
MAX_TTL = 60
EXIT_UNAVAILABLE = 3
BACK_WARNING = ("THE USER IS BACK. Finish the test you are running, release the lease, "
                "and do not start any new test on the screen.")


def session_id():
    for name in ("SCREENLEASE_SESSION", "CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID"):
        if os.environ.get(name):
            return os.environ[name]
    return None


def screen_locked():
    override = os.environ.get("SCREENLEASE_LOCKED")
    if override is not None:
        return override == "1"
    try:
        out = subprocess.check_output(["/usr/sbin/ioreg", "-n", "Root", "-d1", "-a"])
        return bool(plistlib.loads(out).get("IOConsoleLocked", False))
    except Exception:
        return False


def load():
    # A missing or unreadable state file means "the user is here": the safe answer.
    fresh = {"user": "here", "since": time.time(), "leases": [], "finished": []}
    try:
        data = json.loads((STATE_DIR / "state.json").read_text())
        return {**fresh, **data}
    except (OSError, ValueError):
        return fresh


def finish(state, lease, how):
    state["leases"].remove(lease)
    state["finished"] = (state["finished"] + [{**lease, "ended": time.time(), "how": how}])[-50:]


@contextlib.contextmanager
def locked_state():
    """Read, change and save the state while holding an exclusive file lock."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with open(STATE_DIR / "lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = load()
        for lease in list(state["leases"]):
            if lease["expires"] <= time.time():
                finish(state, lease, "expired")
        yield state
        tmp = STATE_DIR / "state.json.tmp"
        tmp.write_text(json.dumps(state, indent=2))
        os.replace(tmp, STATE_DIR / "state.json")


def describe(lease):
    minutes = int((time.time() - lease["started"]) / 60)
    return f'{lease["agent"]}: {lease["task"]} (lease {lease["id"]}, {minutes} min)'


def unavailable_reason(state):
    if state["user"] != "away":
        return "the user is at the machine"
    if screen_locked():
        return "the screen is locked"
    if state["leases"]:
        return "another test has the screen: " + describe(state["leases"][0])
    return None


def set_user(where):
    with locked_state() as state:
        if state["user"] != where:
            state["user"] = where
            state["since"] = time.time()
            if where == "away":
                state["finished"] = []
    if where == "away":
        print("You are marked AWAY. Agents may use the screen. Leave the Mac unlocked.")
    else:
        print("You are marked HERE. No new tests can start.")
        for lease in state["leases"]:
            print("Still running: " + describe(lease))


def take(agent, task, ttl):
    """Return (lease, None) on success or (None, reason)."""
    with locked_state() as state:
        reason = unavailable_reason(state)
        if reason:
            return None, reason
        now = time.time()
        lease = {"id": uuid.uuid4().hex[:8], "agent": agent, "task": task,
                 "session": session_id(), "ttl": ttl, "started": now, "expires": now + ttl * 60}
        state["leases"].append(lease)
        return lease, None


def take_or_wait(args):
    deadline = time.time() + args.timeout * 60
    while True:
        lease, reason = take(args.agent, args.task, args.ttl)
        if lease or not args.wait or time.time() >= deadline:
            return lease, reason
        time.sleep(5)


def renew(lease_id, ttl=None):
    """Return (found, user_is_back)."""
    with locked_state() as state:
        for lease in state["leases"]:
            if lease["id"] == lease_id:
                lease["expires"] = time.time() + (ttl or lease["ttl"]) * 60
                return True, state["user"] != "away"
        return False, state["user"] != "away"


def release(lease_id=None, session=None):
    with locked_state() as state:
        matches = [l for l in state["leases"]
                   if l["id"] == lease_id or (session and l["session"] == session)]
        for lease in matches:
            finish(state, lease, "released")
        return len(matches)


def cmd_status(args):
    with locked_state() as state:
        reason = unavailable_reason(state)
    if args.json:
        print(json.dumps({**state, "locked": screen_locked(),
                          "available": reason is None, "reason": reason}))
    else:
        print(f'User: {state["user"].upper()}')
        print("Screen: free for a test" if reason is None else f"Screen: not available, {reason}")
        for lease in state["leases"]:
            print("Running: " + describe(lease))
    return 0 if reason is None else EXIT_UNAVAILABLE


def cmd_acquire(args):
    lease, reason = take_or_wait(args)
    if not lease:
        print(f"Not available: {reason}. Do not use the screen.", file=sys.stderr)
        return EXIT_UNAVAILABLE
    print(lease["id"])
    print(f"The screen is yours. Run `release {lease['id']}` when done. "
          f"Run `renew {lease['id']}` between steps (expires after {args.ttl} min).", file=sys.stderr)
    return 0


def cmd_renew(args):
    found, back = renew(args.id, args.ttl)
    if not found:
        print("This lease has expired or was released. Stop using the screen and acquire again.",
              file=sys.stderr)
        return EXIT_UNAVAILABLE
    print(BACK_WARNING if back else "Renewed. The user is still away.")
    return 0


def cmd_release(args):
    if not args.id and not (args.mine and session_id()):
        print("Give a lease id (or --mine inside a Claude or Codex session).", file=sys.stderr)
        return 2
    count = release(args.id, session_id() if args.mine else None)
    print("Released. Thank you." if count else "Nothing to release: that lease is already gone.")
    return 0


def cmd_run(args):
    command = args.cmd[1:] if args.cmd[:1] == ["--"] else args.cmd
    if not command:
        print("Nothing to run. Usage: run --agent NAME --task TEXT -- command ...", file=sys.stderr)
        return 2
    args.task = args.task or shlex.join(command)
    lease, reason = take_or_wait(args)
    if not lease:
        print(f"Not available: {reason}. Command not run.", file=sys.stderr)
        return EXIT_UNAVAILABLE

    child = None

    def stop(signum, _frame):
        if child:
            child.send_signal(signum)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGHUP, stop)
    told = False
    try:
        child = subprocess.Popen(command)
        while True:
            try:
                code = child.wait(timeout=2)
                return code if code >= 0 else 128 - code
            except subprocess.TimeoutExpired:
                _found, back = renew(lease["id"])
                if back and not told:
                    print("ScreenLease: " + BACK_WARNING, file=sys.stderr)
                    told = True
    finally:
        release(lease["id"])


# Computer-use tools that do not take the screen away from the user.
HARMLESS_TOOLS = {"request_access", "list_apps", "list_granted_applications",
                  "open_application", "release_full_control"}


def hook_decision(event):
    """Claude Code PreToolUse hook. Return the output object, or None for no opinion."""
    tool = event.get("tool_name", "")
    if not tool.startswith("mcp__computer-use__"):
        return None
    name = tool.rsplit("__", 1)[-1]
    if name.startswith("app_") or name in HARMLESS_TOOLS:
        return None

    def answer(**fields):
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", **fields}}

    session = event.get("session_id")
    with locked_state() as state:
        mine = next((l for l in state["leases"] if session and l["session"] == session), None)
        if mine:
            mine["expires"] = time.time() + mine["ttl"] * 60
            return answer(additionalContext=BACK_WARNING) if state["user"] != "away" else None
        reason = unavailable_reason(state)

    if state["user"] != "away":
        return answer(permissionDecision="ask", permissionDecisionReason=(
            "ScreenLease: you are marked as at the machine. Allow this agent to take the screen?"))
    how = (f'First run: "{SCRIPT}" acquire --agent claude --task "<what you are testing>"'
           if reason is None else "Do not use the screen now.")
    return answer(permissionDecision="deny", permissionDecisionReason=(
        f"ScreenLease: {reason or 'you do not hold a lease'}. {how}"))


def cmd_hook(_args):
    output = hook_decision(json.load(sys.stdin))
    if output:
        print(json.dumps(output))
    return 0


def minutes(text):
    value = int(text)
    if not 1 <= value <= MAX_TTL:
        raise argparse.ArgumentTypeError(f"must be 1 to {MAX_TTL} minutes")
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(prog="screenlease", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    status = sub.add_parser("status", help="is the screen free? exit 0 if yes, 3 if no")
    status.add_argument("--json", action="store_true")
    sub.add_parser("away", help="you are leaving")
    sub.add_parser("back", help="you are at the machine")
    sub.add_parser("toggle", help="switch between away and here")

    for name, text in (("acquire", "take the screen for one test"),
                       ("run", "take the screen, run a command, release")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--agent", required=True, help="who you are")
        p.add_argument("--task", required=name == "acquire", help="what you are testing")
        p.add_argument("--ttl", type=minutes, default=DEFAULT_TTL)
        p.add_argument("--wait", action="store_true", help="wait until the screen is free")
        p.add_argument("--timeout", type=float, default=9, help="minutes to wait (default 9)")
        if name == "run":
            p.add_argument("cmd", nargs=argparse.REMAINDER)

    renew_p = sub.add_parser("renew", help="keep a lease; tells you if the user is back")
    renew_p.add_argument("id")
    renew_p.add_argument("--ttl", type=minutes)
    release_p = sub.add_parser("release", help="the test is done")
    release_p.add_argument("id", nargs="?")
    release_p.add_argument("--mine", action="store_true", help="release this session's lease")
    sub.add_parser("hook", help="Claude Code PreToolUse hook (reads JSON on stdin)")

    args = parser.parse_args(argv)
    if args.command in ("away", "back"):
        set_user("away" if args.command == "away" else "here")
        return 0
    if args.command == "toggle":
        set_user("here" if load()["user"] == "away" else "away")
        return 0
    return {"status": cmd_status, "acquire": cmd_acquire, "renew": cmd_renew,
            "release": cmd_release, "run": cmd_run, "hook": cmd_hook}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
