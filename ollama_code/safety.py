"""Permission gating for tool calls.

Three modes:
  - confirm  (default): prompt the user before any mutating tool runs
  - yolo:    auto-run, but reject patterns on the deny-list
  - unsafe:  auto-run everything, no filtering at all
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Any

from . import tools as tools_mod


class Mode(str, Enum):
    CONFIRM = "confirm"
    YOLO = "yolo"
    UNSAFE = "unsafe"


# Patterns that are flat-out rejected in YOLO mode. Tuned for "you almost
# certainly didn't mean this from a coding agent". UNSAFE bypasses these.
DENY_PATTERNS: list[re.Pattern[str]] = [
    # Unix-style destructive
    re.compile(r"\brm\s+-rf\s+(/|~|\$HOME|\*)\s*$"),
    re.compile(r"\brm\s+-rf\s+/\b"),
    re.compile(r":\(\)\s*\{.*\};\s*:"),  # fork bomb
    re.compile(r"\bmkfs(\.|\s)"),
    re.compile(r"\bdd\s+if=.*of=/dev/(sd|nvme|hd)"),
    re.compile(r">\s*/dev/(sd|nvme|hd)"),
    re.compile(r"\bshutdown\b|\bhalt\b|\bpoweroff\b"),
    re.compile(r"\bchmod\s+-R\s+777\s+/"),
    re.compile(r"\bchown\s+-R\s+.+\s+/\s*$"),
    # Pipe-to-shell installers (any platform)
    re.compile(r"curl\s+[^|]*\|\s*(sh|bash|zsh|pwsh|powershell)\b", re.IGNORECASE),
    re.compile(r"wget\s+[^|]*\|\s*(sh|bash|zsh)\b", re.IGNORECASE),
    re.compile(r"iwr\s+[^|]*\|\s*iex\b", re.IGNORECASE),  # Invoke-WebRequest | iex
    re.compile(r"invoke-expression\b", re.IGNORECASE),
    # Windows / PowerShell destructive
    re.compile(r"\bformat\s+[a-z]:", re.IGNORECASE),
    re.compile(r"\bdel\s+/[fsq]\b.*\\\*", re.IGNORECASE),
    re.compile(r"\brd\s+/s\s+/q\b", re.IGNORECASE),
    re.compile(r"\brmdir\s+/s\s+/q\b", re.IGNORECASE),
    re.compile(r"remove-item\s+.*-recurse.*-force\b.*\\?[a-z]:", re.IGNORECASE),
    re.compile(r"clear-disk\b|clear-recyclebin\b", re.IGNORECASE),
    re.compile(r"\b(stop|restart)-computer\b", re.IGNORECASE),
    re.compile(r"\bshutdown(\.exe)?\s+/[rsg]\b", re.IGNORECASE),
    # VCS footguns
    re.compile(r"\bgit\s+push\s+(-f|--force)"),
    re.compile(r"\bgit\s+reset\s+--hard\b"),
]


@dataclass
class Decision:
    allow: bool
    reason: str = ""


class Gatekeeper:
    def __init__(self, mode: Mode, prompter: Any = None):
        """prompter(name, args, preview) -> bool. Required for CONFIRM mode."""
        self.mode = mode
        self.prompter = prompter

    def check(self, tool_name: str, arguments: dict[str, Any]) -> Decision:
        tool = tools_mod.REGISTRY.get(tool_name)
        if tool is None:
            return Decision(False, f"unknown tool '{tool_name}'")

        # Read-only tools always run.
        if not tool.needs_confirm:
            return Decision(True)

        if self.mode == Mode.UNSAFE:
            return Decision(True)

        # Bash gets the deny-list check in YOLO mode.
        if tool_name == "bash" and self.mode == Mode.YOLO:
            cmd = (arguments.get("command") or "").strip()
            for pat in DENY_PATTERNS:
                if pat.search(cmd):
                    return Decision(False, f"deny-list matched: {pat.pattern}")
            return Decision(True)

        if self.mode == Mode.YOLO:
            return Decision(True)

        # CONFIRM mode: ask the user.
        if self.prompter is None:
            return Decision(False, "no prompter configured for confirm mode")
        preview = self._preview(tool_name, arguments)
        ok = bool(self.prompter(tool_name, arguments, preview))
        return Decision(ok, "" if ok else "user denied")

    def _preview(self, tool_name: str, arguments: dict[str, Any]) -> str:
        if tool_name == "bash":
            return f"$ {arguments.get('command', '')}"
        if tool_name == "write_file":
            content = arguments.get("content", "")
            head = content[:200] + ("...[trunc]" if len(content) > 200 else "")
            return f"write {arguments.get('path')!r}\n---\n{head}"
        if tool_name == "edit_file":
            return (
                f"edit {arguments.get('path')!r}\n"
                f"  - {arguments.get('old', '')[:120]!r}\n"
                f"  + {arguments.get('new', '')[:120]!r}"
            )
        return f"{tool_name}({arguments})"
