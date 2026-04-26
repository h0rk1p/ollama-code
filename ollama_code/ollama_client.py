"""Thin client for the Ollama HTTP API.

Talks to /api/chat with native tool-calling support. Models that support
tool calls (llama3.1, qwen2.5, qwen3, mistral-nemo, command-r, etc.) will
emit `tool_calls` directly. Models that don't can still chat normally;
the agent loop falls back to a text-protocol path if needed.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Iterator

import httpx


DEFAULT_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
DEFAULT_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5-coder:7b")


class OllamaError(RuntimeError):
    pass


@dataclass
class Message:
    role: str
    content: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    tool_name: str | None = None

    def to_api(self) -> dict[str, Any]:
        msg: dict[str, Any] = {"role": self.role, "content": self.content}
        if self.tool_calls:
            msg["tool_calls"] = self.tool_calls
        if self.tool_name:
            msg["tool_name"] = self.tool_name
        return msg


class OllamaClient:
    def __init__(
        self,
        host: str = DEFAULT_HOST,
        model: str = DEFAULT_MODEL,
        timeout: float = 600.0,
    ):
        self.host = host.rstrip("/")
        self.model = model
        self._client = httpx.Client(timeout=timeout)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "OllamaClient":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def list_models(self) -> list[str]:
        try:
            r = self._client.get(f"{self.host}/api/tags")
            r.raise_for_status()
        except httpx.HTTPError as e:
            raise OllamaError(f"could not reach Ollama at {self.host}: {e}") from e
        return [m["name"] for m in r.json().get("models", [])]

    def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
        stream: bool = True,
        options: dict[str, Any] | None = None,
    ) -> Iterator[dict[str, Any]]:
        """Stream chunks from /api/chat. Each chunk is the raw JSON object.

        With stream=False, yields a single chunk containing the full message.
        """
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [m.to_api() for m in messages],
            "stream": stream,
        }
        if tools:
            payload["tools"] = tools
        if options:
            payload["options"] = options

        url = f"{self.host}/api/chat"
        try:
            if stream:
                with self._client.stream("POST", url, json=payload) as r:
                    r.raise_for_status()
                    for line in r.iter_lines():
                        if not line:
                            continue
                        try:
                            yield json.loads(line)
                        except json.JSONDecodeError:
                            continue
            else:
                r = self._client.post(url, json=payload)
                r.raise_for_status()
                yield r.json()
        except httpx.HTTPError as e:
            raise OllamaError(f"chat request failed: {e}") from e

    def chat_collect(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
        options: dict[str, Any] | None = None,
        on_token: Any = None,
    ) -> Message:
        """Stream a chat response and assemble the final assistant Message."""
        content_parts: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        for chunk in self.chat(messages, tools=tools, stream=True, options=options):
            msg = chunk.get("message") or {}
            piece = msg.get("content", "")
            if piece:
                content_parts.append(piece)
                if on_token:
                    on_token(piece)
            calls = msg.get("tool_calls") or []
            if calls:
                tool_calls.extend(calls)
            if chunk.get("done"):
                break
        return Message(
            role="assistant",
            content="".join(content_parts),
            tool_calls=tool_calls,
        )
