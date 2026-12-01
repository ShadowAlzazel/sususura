"""The brain: any OpenAI-compatible chat endpoint. It thinks; it does not format."""
from __future__ import annotations

import json
import logging
from typing import AsyncIterator

import httpx

logger = logging.getLogger("kitten.brain")


class BrainError(RuntimeError):
    pass


class ThinkFilter:
    """Drops <think>...</think> from a stream. Her thoughts are not her reply."""

    OPEN, CLOSE = "<think>", "</think>"

    def __init__(self):
        self.inside = False
        self.buf = ""

    def feed(self, piece: str) -> str:
        self.buf += piece
        out = ""
        while self.buf:
            tag = self.CLOSE if self.inside else self.OPEN
            i = self.buf.find(tag)
            if i >= 0:
                if not self.inside:
                    out += self.buf[:i]
                self.buf = self.buf[i + len(tag):]
                self.inside = not self.inside
                continue
            # keep a possible partial tag for the next piece
            keep = next((k for k in range(len(tag) - 1, 0, -1) if self.buf.endswith(tag[:k])), 0)
            if not self.inside:
                out += self.buf[: len(self.buf) - keep]
            self.buf = self.buf[len(self.buf) - keep:] if keep else ""
            break
        return out

    def flush(self) -> str:
        rest, self.buf = ("" if self.inside else self.buf), ""
        return rest


class Brain:
    def __init__(self, url: str, model: str, key: str = "", timeout: float = 60.0):
        self.url = url.rstrip("/")
        self.model = model
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        self.http = httpx.AsyncClient(headers=headers, timeout=timeout)

    async def close(self) -> None:
        await self.http.aclose()

    async def stream(self, messages: list[dict], *, temperature: float = 0.9,
                     max_tokens: int = 300) -> AsyncIterator[str]:
        body = {"model": self.model, "messages": messages, "stream": True,
                "temperature": temperature, "max_tokens": max_tokens}
        think = ThinkFilter()
        try:
            async with self.http.stream("POST", f"{self.url}/chat/completions", json=body) as r:
                if r.status_code >= 400:
                    raise BrainError(f"{r.status_code}: {(await r.aread())[:300]!r}")
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        delta = json.loads(data)["choices"][0].get("delta", {})
                    except (ValueError, KeyError, IndexError):
                        continue
                    piece = think.feed(delta.get("content") or "")
                    if piece:
                        yield piece
        except httpx.HTTPError as err:
            raise BrainError(str(err)) from err
        tail = think.flush()
        if tail:
            yield tail

    async def complete(self, messages: list[dict], **kw) -> str:
        return "".join([p async for p in self.stream(messages, **kw)]).strip()
