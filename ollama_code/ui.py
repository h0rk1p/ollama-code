"""Terminal UI helpers: pretty output via rich + interactive prompts."""

from __future__ import annotations

import sys
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.text import Text


class UI:
    def __init__(self, console: Console | None = None, quiet: bool = False):
        self.console = console or Console()
        self.quiet = quiet
        self._streaming = False

    def info(self, msg: str) -> None:
        if not self.quiet:
            self.console.print(f"[dim]{msg}[/dim]")

    def warn(self, msg: str) -> None:
        self.console.print(f"[yellow]! {msg}[/yellow]")

    def error(self, msg: str) -> None:
        self.console.print(f"[red]✗ {msg}[/red]")

    def banner(self, model: str, host: str, mode: str) -> None:
        if self.quiet:
            return
        body = (
            f"[bold]ollama-code[/bold]\n"
            f"model: [cyan]{model}[/cyan]   host: [cyan]{host}[/cyan]   mode: [magenta]{mode}[/magenta]\n"
            f"type [bold]/help[/bold] for commands, [bold]/exit[/bold] to quit"
        )
        self.console.print(Panel(body, border_style="blue"))

    def assistant_label(self) -> None:
        if self.quiet:
            return
        self.console.print("[bold green]assistant[/bold green]:", end=" ")

    def stream_token(self, piece: str) -> None:
        if self.quiet:
            return
        if not self._streaming:
            self.assistant_label()
            self._streaming = True
        self.console.print(piece, end="", soft_wrap=True, highlight=False)
        sys.stdout.flush()

    def end_stream(self) -> None:
        if self.quiet:
            return
        if self._streaming:
            self.console.print()
            self._streaming = False

    def tool_call(self, name: str, args: dict[str, Any]) -> None:
        if self.quiet:
            return
        if name == "bash":
            self.console.print(
                Panel(
                    Syntax(args.get("command", ""), "bash", theme="ansi_dark", line_numbers=False),
                    title=f"[yellow]tool[/yellow] {name}",
                    border_style="yellow",
                )
            )
            return
        arg_preview = ", ".join(f"{k}={_short(v)}" for k, v in args.items())
        self.console.print(f"[yellow]→ {name}[/yellow]({arg_preview})")

    def tool_result(self, name: str, result: str) -> None:
        if self.quiet:
            return
        truncated = result if len(result) <= 2000 else result[:2000] + "\n...[truncated for display]"
        self.console.print(
            Panel(
                Text(truncated),
                title=f"[dim]result[/dim] {name}",
                border_style="dim",
            )
        )

    def confirm_tool(self, name: str, args: dict[str, Any], preview: str) -> bool:
        self.console.print(
            Panel(
                Text(preview),
                title=f"[bold yellow]run {name}?[/bold yellow]",
                border_style="yellow",
            )
        )
        try:
            answer = input("approve? [y/N/a=allow-all-this-session] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            self.console.print()
            return False
        if answer == "a":
            return _ALLOW_ALL.set(True)
        return answer in ("y", "yes")


class _AllowAllFlag:
    def __init__(self) -> None:
        self.value = False

    def get(self) -> bool:
        return self.value

    def set(self, v: bool) -> bool:
        self.value = v
        return v


_ALLOW_ALL = _AllowAllFlag()


def is_allow_all() -> bool:
    return _ALLOW_ALL.get()


def _short(v: Any, n: int = 60) -> str:
    s = str(v)
    return s if len(s) <= n else s[:n] + "..."
