"""Agent loop: send messages, dispatch tool calls, loop until the model stops."""

from __future__ import annotations

import json
import os
import platform
from dataclasses import dataclass, field
from typing import Any

from . import tools as tools_mod
from .ollama_client import Message, OllamaClient
from .safety import Gatekeeper


SYSTEM_PROMPT = """You are ollama-code, a terminal-native coding agent running locally via Ollama.

You have direct access to the user's machine through tools:
- bash: run shell commands
- read_file / write_file / edit_file: file I/O
- list_dir / grep: explore the codebase

Guidelines:
- Be concise. Prefer doing over explaining.
- Use tools to inspect the project before guessing. Read before you write; list before you read.
- For multi-step work, take one action at a time and observe the result.
- When you're done, give a short final summary. Don't ask for permission to begin obvious work.
- Working directory: {cwd}
- OS: {os}
"""


@dataclass
class Agent:
    client: OllamaClient
    gatekeeper: Gatekeeper
    ui: Any = None  # something with .info(), .tool_call(), .tool_result(), .stream_token(), .assistant_text()
    system_prompt: str | None = None
    max_iters: int = 50
    history: list[Message] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.history:
            sys_text = self.system_prompt or SYSTEM_PROMPT.format(
                cwd=os.getcwd(), os=platform.platform()
            )
            self.history.append(Message(role="system", content=sys_text))

    def send(self, user_input: str) -> str:
        """Send a user message, run tool-call loop, return the final assistant text."""
        self.history.append(Message(role="user", content=user_input))

        final_text = ""
        for _ in range(self.max_iters):
            buffer: list[str] = []

            def on_token(piece: str, _b: list[str] = buffer) -> None:
                _b.append(piece)
                if self.ui:
                    self.ui.stream_token(piece)

            assistant = self.client.chat_collect(
                self.history,
                tools=tools_mod.schemas(),
                on_token=on_token,
            )
            self.history.append(assistant)

            if buffer and self.ui:
                self.ui.end_stream()

            if not assistant.tool_calls:
                final_text = assistant.content.strip()
                return final_text

            # Run each tool call, append a tool message per call.
            for call in assistant.tool_calls:
                fn = (call.get("function") or {})
                name = fn.get("name") or call.get("name") or ""
                raw_args = fn.get("arguments", call.get("arguments", {}))
                args = _coerce_args(raw_args)

                if self.ui:
                    self.ui.tool_call(name, args)

                decision = self.gatekeeper.check(name, args)
                if not decision.allow:
                    result = f"BLOCKED: {decision.reason}"
                else:
                    result = tools_mod.call(name, args)

                if self.ui:
                    self.ui.tool_result(name, result)

                self.history.append(
                    Message(role="tool", content=result, tool_name=name)
                )

        # Hit the iteration cap.
        return final_text or "(reached max tool-call iterations without a final answer)"


def _coerce_args(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {"value": parsed}
        except json.JSONDecodeError:
            return {"value": raw}
    return {}
