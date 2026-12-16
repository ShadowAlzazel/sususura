"""The brain: any OpenAI-compatible chat endpoint, or Claude. It thinks; it does not format."""
from __future__ import annotations

import json
import logging
from typing import AsyncIterator

import httpx

from . import render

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
                     max_tokens: int = 300, meta: dict | None = None) -> AsyncIterator[str]:
        """meta, when given, is filled with model, usage and finish for the journal."""
        body = {"model": self.model, "messages": messages, "stream": True,
                "temperature": temperature, "max_tokens": max_tokens,
                "stream_options": {"include_usage": True}}
        meta = {} if meta is None else meta
        meta["model"] = self.model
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
                        chunk = json.loads(data)
                        if chunk.get("usage"):
                            meta["usage"] = openai_usage(chunk["usage"])
                        choice = chunk["choices"][0]
                        if choice.get("finish_reason"):
                            meta["finish"] = choice["finish_reason"]
                        delta = choice.get("delta") or {}
                    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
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


def openai_usage(u: dict) -> dict:
    cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
    return {"prompt_tokens": u.get("prompt_tokens", 0), "completion_tokens": u.get("completion_tokens", 0),
            "cache_read_tokens": cached or 0, "cache_write_tokens": 0}


def claude_usage(u) -> dict:
    return {"prompt_tokens": (u.input_tokens or 0) + (u.cache_read_input_tokens or 0)
            + (u.cache_creation_input_tokens or 0),
            "completion_tokens": u.output_tokens or 0,
            "cache_read_tokens": u.cache_read_input_tokens or 0,
            "cache_write_tokens": u.cache_creation_input_tokens or 0}


CLAUDE_FINISH = {"end_turn": "stop", "max_tokens": "length", "stop_sequence": "stop"}


def for_claude(messages: list[dict]) -> tuple[str, list[dict]]:
    """OpenAI-shaped messages -> (system, messages) for the Messages API."""
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    rest = [{"role": m["role"], "content": m["content"] if isinstance(m["content"], str)
             else [render.claude_part(p) for p in m["content"]]}
            for m in messages if m["role"] != "system" and m["content"]]
    if not rest or rest[0]["role"] != "user":
        rest.insert(0, {"role": "user", "content": render.CONVO_OPENS})
    return system, rest


class ClaudeBrain:
    """Claude through the Anthropic SDK. Same stream()/complete() as Brain."""

    def __init__(self, model: str, key: str, timeout: float = 60.0):
        import anthropic                                    # only needed for BRAIN=anthropic
        self._errors = anthropic.APIError
        self.model = model
        self.client = anthropic.AsyncAnthropic(api_key=key, timeout=timeout)

    async def close(self) -> None:
        await self.client.close()

    async def stream(self, messages: list[dict], *, temperature: float = 0.9,
                     max_tokens: int = 300, meta: dict | None = None) -> AsyncIterator[str]:
        # temperature is ignored: Haiku 5.5 rejects non-default sampling.
        system, msgs = for_claude(messages)
        meta = {} if meta is None else meta
        meta.update(model=self.model, brain_notes=["this model takes no temperature; it was not sent"])
        think = ThinkFilter()
        try:
            async with self.client.messages.stream(
                    model=self.model, max_tokens=max_tokens, system=system, messages=msgs,
                    thinking={"type": "disabled"}, output_config={"effort": "low"}) as s:
                async for text in s.text_stream:
                    piece = think.feed(text)
                    if piece:
                        yield piece
                final = await s.get_final_message()
                meta["usage"] = claude_usage(final.usage)
                meta["finish"] = CLAUDE_FINISH.get(final.stop_reason, final.stop_reason)
        except self._errors as err:
            raise BrainError(str(err)) from err
        tail = think.flush()
        if tail:
            yield tail

    async def complete(self, messages: list[dict], **kw) -> str:
        return "".join([p async for p in self.stream(messages, **kw)]).strip()


def make_brain(cfg):
    if cfg.brain == "anthropic":
        return ClaudeBrain(cfg.anthropic_model, cfg.anthropic_key, cfg.brain_timeout)
    return Brain(cfg.brain_url, cfg.brain_model, cfg.brain_key, cfg.brain_timeout)
