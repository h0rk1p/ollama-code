"""Tool definitions exposed to the model + their handlers.

Each tool returns a string which is appended back to the conversation
as a `tool` role message. Errors are returned as strings (not raised),
so the model can react to them.
"""

from __future__ import annotations

import fnmatch
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


IS_WINDOWS = sys.platform.startswith("win")
MAX_OUTPUT_BYTES = 64 * 1024  # cap tool output to avoid blowing context


def _resolve_shell() -> tuple[list[str] | None, bool]:
    """Return (argv_prefix, use_shell_flag).

    On Windows, prefer PowerShell (pwsh > powershell) so Unix-style aliases
    (ls, cat, rm, pwd, ...) Just Work. Fall back to cmd.exe via shell=True.
    On Unix, use shell=True which routes through /bin/sh.
    """
    if not IS_WINDOWS:
        return None, True
    pwsh = shutil.which("pwsh") or shutil.which("powershell")
    if pwsh:
        return [pwsh, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command"], False
    return None, True  # cmd.exe via shell=True


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[..., str]
    needs_confirm: bool = False  # mutating / shell tools default True via registry below

    def schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


def _truncate(s: str) -> str:
    b = s.encode("utf-8", errors="replace")
    if len(b) <= MAX_OUTPUT_BYTES:
        return s
    head = b[:MAX_OUTPUT_BYTES].decode("utf-8", errors="replace")
    return head + f"\n\n... [truncated {len(b) - MAX_OUTPUT_BYTES} bytes]"


def bash(command: str, cwd: str | None = None, timeout: int = 120) -> str:
    """Run a shell command. Uses /bin/sh on Unix, PowerShell or cmd.exe on Windows."""
    if not command or not command.strip():
        return "error: empty command"
    argv_prefix, use_shell = _resolve_shell()
    try:
        if argv_prefix:
            proc = subprocess.run(
                argv_prefix + [command],
                cwd=cwd or os.getcwd(),
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        else:
            proc = subprocess.run(
                command,
                shell=use_shell,
                cwd=cwd or os.getcwd(),
                capture_output=True,
                text=True,
                timeout=timeout,
            )
    except subprocess.TimeoutExpired:
        return f"error: command timed out after {timeout}s"
    except Exception as e:
        return f"error: {e}"

    parts = []
    if proc.stdout:
        parts.append(proc.stdout)
    if proc.stderr:
        parts.append(f"[stderr]\n{proc.stderr}")
    parts.append(f"[exit {proc.returncode}]")
    return _truncate("\n".join(parts))


def read_file(path: str, offset: int = 0, limit: int = 2000) -> str:
    p = Path(path).expanduser()
    if not p.exists():
        return f"error: {path} does not exist"
    if p.is_dir():
        return f"error: {path} is a directory"
    try:
        with p.open("r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except Exception as e:
        return f"error: {e}"
    end = min(len(lines), offset + limit) if limit else len(lines)
    selected = lines[offset:end]
    numbered = "".join(f"{i + offset + 1}\t{line}" for i, line in enumerate(selected))
    return _truncate(numbered or "(empty)")


def write_file(path: str, content: str) -> str:
    p = Path(path).expanduser()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    except Exception as e:
        return f"error: {e}"
    return f"wrote {len(content)} chars to {p}"


def edit_file(path: str, old: str, new: str, replace_all: bool = False) -> str:
    p = Path(path).expanduser()
    if not p.exists():
        return f"error: {path} does not exist"
    try:
        text = p.read_text(encoding="utf-8")
    except Exception as e:
        return f"error: {e}"
    if old not in text:
        return "error: old string not found in file"
    count = text.count(old)
    if count > 1 and not replace_all:
        return f"error: old string matches {count} times; pass replace_all=true or include more context"
    new_text = text.replace(old, new) if replace_all else text.replace(old, new, 1)
    try:
        p.write_text(new_text, encoding="utf-8")
    except Exception as e:
        return f"error: {e}"
    return f"replaced {count if replace_all else 1} occurrence(s) in {p}"


def list_dir(path: str = ".") -> str:
    p = Path(path).expanduser()
    if not p.exists():
        return f"error: {path} does not exist"
    if not p.is_dir():
        return f"error: {path} is not a directory"
    try:
        entries = sorted(p.iterdir(), key=lambda e: (not e.is_dir(), e.name.lower()))
    except Exception as e:
        return f"error: {e}"
    lines = []
    for e in entries:
        marker = "/" if e.is_dir() else ""
        try:
            size = "" if e.is_dir() else f" {e.stat().st_size}b"
        except OSError:
            size = ""
        lines.append(f"{e.name}{marker}{size}")
    return _truncate("\n".join(lines) or "(empty)")


def grep(pattern: str, path: str = ".", glob: str | None = None, max_results: int = 200) -> str:
    """Recursive regex search, pure-Python so it works on Windows too."""
    try:
        regex = re.compile(pattern)
    except re.error as e:
        return f"error: invalid regex: {e}"
    root = Path(path).expanduser()
    if not root.exists():
        return f"error: {path} does not exist"

    hits: list[str] = []
    skip_dirs = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"}
    targets: list[Path] = [root] if root.is_file() else []
    if root.is_dir():
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in skip_dirs]
            for fn in filenames:
                if glob and not fnmatch.fnmatch(fn, glob):
                    continue
                targets.append(Path(dirpath) / fn)

    for fp in targets:
        try:
            with fp.open("r", encoding="utf-8", errors="ignore") as f:
                for i, line in enumerate(f, 1):
                    if regex.search(line):
                        hits.append(f"{fp}:{i}: {line.rstrip()}")
                        if len(hits) >= max_results:
                            hits.append(f"... [stopped at {max_results} matches]")
                            return _truncate("\n".join(hits))
        except (OSError, UnicodeDecodeError):
            continue
    return _truncate("\n".join(hits) or "(no matches)")


REGISTRY: dict[str, Tool] = {
    "bash": Tool(
        name="bash",
        description="Execute a shell command on the host system. Use for builds, tests, git, package managers, file ops not covered by other tools, etc.",
        parameters={
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "The shell command to run"},
                "cwd": {"type": "string", "description": "Working directory (default: cwd)"},
                "timeout": {"type": "integer", "description": "Timeout in seconds (default 120)"},
            },
            "required": ["command"],
        },
        handler=bash,
        needs_confirm=True,
    ),
    "read_file": Tool(
        name="read_file",
        description="Read a text file from disk with optional line offset/limit.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "offset": {"type": "integer", "description": "0-based line offset"},
                "limit": {"type": "integer", "description": "Max lines to return"},
            },
            "required": ["path"],
        },
        handler=read_file,
        needs_confirm=False,
    ),
    "write_file": Tool(
        name="write_file",
        description="Write/overwrite a file with the given content. Creates parent dirs as needed.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"},
            },
            "required": ["path", "content"],
        },
        handler=write_file,
        needs_confirm=True,
    ),
    "edit_file": Tool(
        name="edit_file",
        description="Replace an exact string in a file. Fails if the string isn't unique unless replace_all=true.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "old": {"type": "string"},
                "new": {"type": "string"},
                "replace_all": {"type": "boolean"},
            },
            "required": ["path", "old", "new"],
        },
        handler=edit_file,
        needs_confirm=True,
    ),
    "list_dir": Tool(
        name="list_dir",
        description="List entries in a directory.",
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}},
        },
        handler=list_dir,
        needs_confirm=False,
    ),
    "grep": Tool(
        name="grep",
        description="Recursively search for a regex pattern in files.",
        parameters={
            "type": "object",
            "properties": {
                "pattern": {"type": "string"},
                "path": {"type": "string"},
                "glob": {"type": "string", "description": "Filename glob, e.g. '*.py'"},
            },
            "required": ["pattern"],
        },
        handler=grep,
        needs_confirm=False,
    ),
}


def schemas() -> list[dict[str, Any]]:
    return [t.schema() for t in REGISTRY.values()]


def call(name: str, arguments: dict[str, Any]) -> str:
    tool = REGISTRY.get(name)
    if not tool:
        return f"error: unknown tool '{name}'"
    try:
        return tool.handler(**arguments)
    except TypeError as e:
        return f"error: bad arguments for {name}: {e}"
    except Exception as e:
        return f"error: {name} failed: {e}"
