import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

INSTALL = str(Path(__file__).resolve().parent.parent / "install.py")


class InstallTest(unittest.TestCase):
    def test_install_twice_then_uninstall_keeps_existing_settings(self):
        with tempfile.TemporaryDirectory() as home:
            claude = Path(home) / ".claude"
            claude.mkdir()
            (Path(home) / ".codex").mkdir()
            settings = {"theme": "dark", "hooks": {"PreToolUse": [
                {"matcher": "Bash", "hooks": [{"type": "command", "command": "mine"}]}]}}
            (claude / "settings.json").write_text(json.dumps(settings))
            (claude / "CLAUDE.md").write_text("# Mine\n")

            def install(*args):
                subprocess.run([sys.executable, INSTALL, *args], check=True, capture_output=True,
                               env={**os.environ, "HOME": home})

            install()
            install()
            after = json.loads((claude / "settings.json").read_text())
            self.assertEqual(len(after["hooks"]["PreToolUse"]), 2)
            for path in (claude / "CLAUDE.md", Path(home) / ".codex" / "AGENTS.md"):
                text = path.read_text()
                self.assertEqual(text.count("screenlease:start"), 1)
                self.assertNotIn("{{CLI}}", text)
            self.assertTrue((claude / "CLAUDE.md").read_text().startswith("# Mine\n"))

            install("--uninstall")
            self.assertEqual(json.loads((claude / "settings.json").read_text()), settings)
            self.assertEqual((claude / "CLAUDE.md").read_text(), "# Mine\n")


if __name__ == "__main__":
    unittest.main()
