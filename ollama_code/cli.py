"""ollama-code CLI entrypoint."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any

from prompt_toolkit import PromptSession
from prompt_toolkit.history import FileHistory
from rich.console import Console

from . import __version__
from .agent import Agent
from .ollama_client import DEFAULT_HOST, DEFAULT_MODEL, OllamaClient, OllamaError
from .safety import Gatekeeper, Mode
from .ui import UI, is_allow_all


HISTORY_FILE = Path.home() / ".ollama-code-history"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="ollama-code",
        description="Terminal-native AI coding agent powered by local Ollama.",
    )
    p.add_argument("-p", "--prompt", help="One-shot prompt; print response and exit")
    p.add_argument("-m", "--model", default=DEFAULT_MODEL,
                   help=f"Ollama model name (default: {DEFAULT_MODEL}, env: OLLAMA_MODEL)")
    p.add_argument("--host", default=DEFAULT_HOST,
                   help=f"Ollama host URL (default: {DEFAULT_HOST}, env: OLLAMA_HOST)")
    p.add_argument("--system", help="Override the system prompt")
    p.add_argument("--system-file", help="Read system prompt from a file")

    g = p.add_mutually_exclusive_group()
    g.add_argument("--yolo", action="store_true",
                   help="Auto-run tools; reject only deny-listed patterns")
    g.add_argument("--unsafe", action="store_true",
                   help="Auto-run everything with no filtering (dangerous)")

    p.add_argument("--max-iters", type=int, default=50,
                   help="Maximum tool-call iterations per turn (default: 50)")
    p.add_argument("--quiet", action="store_true", help="Suppress non-essential output")
    p.add_argument("--list-models", action="store_true",
                   help="List models available on the Ollama host and exit")
    p.add_argument("-V", "--version", action="version", version=f"ollama-code {__version__}")
    return p


def resolve_mode(args: argparse.Namespace) -> Mode:
    if args.unsafe:
        return Mode.UNSAFE
    if args.yolo:
        return Mode.YOLO
    return Mode.CONFIRM


def load_system_prompt(args: argparse.Namespace) -> str | None:
    if args.system:
        return args.system
    if args.system_file:
        return Path(args.system_file).expanduser().read_text(encoding="utf-8")
    return None


def make_prompter(ui: UI):
    def prompter(name: str, args: dict[str, Any], preview: str) -> bool:
        if is_allow_all():
            return True
        return ui.confirm_tool(name, args, preview)
    return prompter


HELP_TEXT = """Slash commands:
  /help          Show this help
  /clear         Reset conversation history
  /model NAME    Switch model
  /mode NAME     Switch safety mode (confirm | yolo | unsafe)
  /exit, /quit   Exit
"""


def repl(agent: Agent, ui: UI, args: argparse.Namespace) -> int:
    session = PromptSession(history=FileHistory(str(HISTORY_FILE)))
    ui.banner(args.model, args.host, resolve_mode(args).value)

    while True:
        try:
            text = session.prompt("> ").strip()
        except (EOFError, KeyboardInterrupt):
            ui.info("bye")
            return 0
        if not text:
            continue

        if text.startswith("/"):
            cmd, _, rest = text[1:].partition(" ")
            cmd = cmd.lower()
            rest = rest.strip()
            if cmd in ("exit", "quit"):
                return 0
            if cmd == "help":
                ui.console.print(HELP_TEXT)
                continue
            if cmd == "clear":
                agent.history = agent.history[:1]  # keep system prompt
                ui.info("history cleared")
                continue
            if cmd == "model":
                if not rest:
                    ui.warn(f"current model: {agent.client.model}")
                    continue
                agent.client.model = rest
                ui.info(f"model -> {rest}")
                continue
            if cmd == "mode":
                try:
                    m = Mode(rest)
                except ValueError:
                    ui.warn("mode must be one of: confirm | yolo | unsafe")
                    continue
                agent.gatekeeper.mode = m
                ui.info(f"mode -> {m.value}")
                continue
            ui.warn(f"unknown command: /{cmd}")
            continue

        try:
            agent.send(text)
        except OllamaError as e:
            ui.error(str(e))
        except KeyboardInterrupt:
            ui.warn("interrupted")


def one_shot(agent: Agent, ui: UI, prompt: str) -> int:
    try:
        text = agent.send(prompt)
    except OllamaError as e:
        ui.error(str(e))
        return 1
    if text and ui.quiet:
        print(text)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    ui = UI(console=Console(), quiet=args.quiet)

    client = OllamaClient(host=args.host, model=args.model)

    if args.list_models:
        try:
            models = client.list_models()
        except OllamaError as e:
            ui.error(str(e))
            return 1
        for m in models:
            print(m)
        return 0

    mode = resolve_mode(args)
    gatekeeper = Gatekeeper(mode=mode, prompter=make_prompter(ui))

    agent = Agent(
        client=client,
        gatekeeper=gatekeeper,
        ui=ui,
        system_prompt=load_system_prompt(args),
        max_iters=args.max_iters,
    )

    try:
        if args.prompt:
            return one_shot(agent, ui, args.prompt)
        return repl(agent, ui, args)
    finally:
        client.close()


if __name__ == "__main__":
    sys.exit(main())
