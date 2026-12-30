import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

CLI = str(Path(__file__).resolve().parent.parent / "screenlease.py")
TOOL = "mcp__computer-use__left_click"


class ScreenLeaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = {**os.environ, "SCREENLEASE_STATE_DIR": self.tmp.name,
                    "SCREENLEASE_LOCKED": "0", "SCREENLEASE_SESSION": "session-a"}

    def cli(self, *args, stdin=None, **env):
        return subprocess.run([sys.executable, CLI, *args], input=stdin, text=True,
                              capture_output=True, env={**self.env, **env}, timeout=60)

    def status(self):
        return json.loads(self.cli("status", "--json").stdout)

    def acquire(self, *extra, **env):
        return self.cli("acquire", "--agent", "a", "--task", "t", *extra, **env)

    def hook(self, tool=TOOL, session="session-a"):
        out = self.cli("hook", stdin=json.dumps({"tool_name": tool, "session_id": session})).stdout
        return json.loads(out)["hookSpecificOutput"] if out else None

    def edit_state(self, change):
        path = Path(self.tmp.name) / "state.json"
        state = json.loads(path.read_text())
        change(state)
        path.write_text(json.dumps(state))

    def test_starts_as_here_and_refuses(self):
        self.assertEqual(self.status()["user"], "here")
        result = self.acquire()
        self.assertEqual(result.returncode, 3)
        self.assertIn("user is at the machine", result.stderr)

    def test_broken_state_file_counts_as_here(self):
        (Path(self.tmp.name) / "state.json").write_text("{not json")
        self.assertEqual(self.acquire().returncode, 3)

    def test_one_lease_at_a_time(self):
        self.cli("away")
        first = self.acquire()
        self.assertEqual(first.returncode, 0)
        self.assertEqual(self.acquire().returncode, 3)
        self.cli("release", first.stdout.strip())
        self.assertEqual(self.acquire().returncode, 0)

    def test_parallel_acquires_give_one_winner(self):
        self.cli("away")
        procs = [subprocess.Popen([sys.executable, CLI, "acquire", "--agent", str(i), "--task", "t"],
                                  env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                 for i in range(8)]
        for p in procs:
            p.communicate(timeout=60)
        self.assertEqual(sorted(p.returncode for p in procs), [0] + [3] * 7)

    def test_return_keeps_running_test_but_blocks_new_ones(self):
        self.cli("away")
        lease = self.acquire().stdout.strip()
        self.assertIn("Still running", self.cli("back").stdout)
        renewed = self.cli("renew", lease)
        self.assertEqual(renewed.returncode, 0)
        self.assertIn("THE USER IS BACK", renewed.stdout)
        self.cli("release", lease)
        self.assertEqual(self.acquire().returncode, 3)
        self.assertEqual(self.status()["leases"], [])

    def test_forgotten_lease_expires(self):
        self.cli("away")
        lease = self.acquire().stdout.strip()
        self.edit_state(lambda s: s["leases"][0].update(expires=time.time() - 1))
        status = self.status()
        self.assertEqual(status["leases"], [])
        self.assertEqual(status["finished"][0]["how"], "expired")
        self.assertEqual(self.cli("renew", lease).returncode, 3)

    def test_locked_screen_refuses(self):
        self.cli("away")
        self.assertIn("locked", self.acquire(SCREENLEASE_LOCKED="1").stderr)

    def test_release_mine(self):
        self.cli("away")
        self.acquire()
        self.cli("release", "--mine", SCREENLEASE_SESSION="someone-else")
        self.assertEqual(len(self.status()["leases"]), 1)
        self.cli("release", "--mine")
        self.assertEqual(self.status()["leases"], [])

    def test_wait_gets_the_screen_when_user_leaves(self):
        proc = subprocess.Popen([sys.executable, CLI, "acquire", "--agent", "a", "--task", "t",
                                 "--wait", "--timeout", "1"],
                                env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        time.sleep(1)
        self.cli("away")
        proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 0)

    def test_run_releases_and_passes_exit_code(self):
        self.cli("away")
        result = self.cli("run", "--agent", "a", "--", sys.executable, "-c", "raise SystemExit(7)")
        self.assertEqual(result.returncode, 7)
        self.assertEqual(self.status()["leases"], [])
        self.cli("run", "--agent", "a", "--", "/no/such/command")
        self.assertEqual(self.status()["leases"], [])

    def test_run_does_not_start_when_user_is_here(self):
        marker = Path(self.tmp.name) / "ran"
        result = self.cli("run", "--agent", "a", "--", "touch", str(marker))
        self.assertEqual(result.returncode, 3)
        self.assertFalse(marker.exists())

    def test_hook_asks_when_user_is_here(self):
        self.assertEqual(self.hook()["permissionDecision"], "ask")

    def test_hook_denies_without_a_lease_when_away(self):
        self.cli("away")
        self.assertEqual(self.hook()["permissionDecision"], "deny")

    def test_hook_lets_the_lease_holder_through(self):
        self.cli("away")
        self.acquire()
        self.assertIsNone(self.hook())
        self.assertEqual(self.hook(session="session-b")["permissionDecision"], "deny")
        self.cli("back")
        after = self.hook()
        self.assertNotIn("permissionDecision", after)
        self.assertIn("THE USER IS BACK", after["additionalContext"])

    def test_hook_ignores_background_and_other_tools(self):
        for tool in ("mcp__computer-use__app_click", "mcp__computer-use__list_apps", "Bash"):
            self.assertIsNone(self.hook(tool=tool), tool)


if __name__ == "__main__":
    unittest.main()
