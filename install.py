#!/usr/bin/env python3
"""Tell Claude Code and Codex about ScreenLease. Undo with --uninstall.

Changes only:
  ~/.claude/CLAUDE.md      adds a marked block of instructions
  ~/.codex/AGENTS.md       the same block, if ~/.codex exists
  ~/.claude/settings.json  adds a hook that checks full-screen computer use
"""
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CLI = ROOT / "screenlease.py"
START, END = "<!-- screenlease:start -->", "<!-- screenlease:end -->"
HOOK_COMMAND = f'"{CLI}" hook'


def set_block(path, body):
    """Replace our marked block in a text file, or remove it when body is None."""
    old = path.read_text() if path.exists() else ""
    rest = re.sub(rf"\n*{START}.*?{END}\n?", "\n", old, flags=re.S).strip("\n")
    parts = [rest] if rest else []
    if body:
        parts.append(f"{START}\n{body.strip()}\n{END}")
    if path.exists() or parts:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n\n".join(parts) + "\n" if parts else "")
        print(("Updated " if body else "Cleaned ") + str(path))


def set_hook(path, install):
    original = path.read_text() if path.exists() else ""
    settings = json.loads(original or "{}")  # stop here rather than overwrite a broken file
    hooks = settings.setdefault("hooks", {})
    groups = [g for g in hooks.get("PreToolUse", [])
              if not any(h.get("command") == HOOK_COMMAND for h in g.get("hooks", []))]
    if install:
        groups.append({"matcher": "mcp__computer-use__.*",
                       "hooks": [{"type": "command", "command": HOOK_COMMAND, "timeout": 10}]})
    if groups:
        hooks["PreToolUse"] = groups
    else:
        hooks.pop("PreToolUse", None)
    if not hooks:
        del settings["hooks"]
    if settings == json.loads(original or "{}"):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if original:
        shutil.copy2(path, path.with_name(path.name + ".before-screenlease"))
    path.write_text(json.dumps(settings, indent=2) + "\n")
    print(("Added the hook to " if install else "Removed the hook from ") + str(path))


def main():
    install = "--uninstall" not in sys.argv[1:]
    home = Path.home()
    body = (ROOT / "AGENT_INSTRUCTIONS.md").read_text().replace("{{CLI}}", str(CLI)) if install else None
    set_hook(home / ".claude" / "settings.json", install)
    set_block(home / ".claude" / "CLAUDE.md", body)
    if (home / ".codex").is_dir():
        set_block(home / ".codex" / "AGENTS.md", body)


if __name__ == "__main__":
    main()
