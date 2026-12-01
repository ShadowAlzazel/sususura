"""Hearing: any OpenAI-compatible /audio/transcriptions (faster-whisper-server, Groq, OpenAI...)."""
from __future__ import annotations

import io
import logging
import wave

import httpx
import numpy as np

logger = logging.getLogger("kitten.ear")

SR = 16_000
MIN_SAMPLES = int(0.25 * SR)


def wav16k(pcm: np.ndarray) -> bytes:
    """float32 mono 16k in [-1, 1] -> 16-bit wav bytes."""
    ints = (np.clip(pcm, -1.0, 1.0) * 32767.0).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(ints.tobytes())
    return buf.getvalue()


def model_problem(url: str, model: str, key: str = "", get=httpx.get) -> str:
    """For --check: is the ear model on the server? speaches doesn't fetch it by itself."""
    url = url.rstrip("/")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    try:
        r = get(f"{url}/models", headers=headers, timeout=5)
        r.raise_for_status()
        ids = {m.get("id") for m in r.json().get("data", [])}
    except Exception as err:
        return f"can't reach {url}: {err}"
    if model not in ids:
        return f"{model} isn't on the server (speaches: POST {url}/models/{model})"
    return ""


class Segment:
    """One speaker's live utterance: feed() while they talk, flush() at a pause."""

    def __init__(self, ear: "Ear"):
        self.ear = ear
        self._buf: list[np.ndarray] = []
        self._n = 0

    async def feed(self, pcm: np.ndarray) -> None:
        if pcm.size:
            self._buf.append(pcm)
            self._n += pcm.size

    async def flush(self) -> str:
        if self._n < MIN_SAMPLES:
            self._buf.clear()
            self._n = 0
            return ""
        pcm = np.concatenate(self._buf)
        self._buf.clear()
        self._n = 0
        return await self.ear.transcribe(pcm)

    async def close(self) -> None:
        self._buf.clear()
        self._n = 0


class Ear:
    def __init__(self, url: str, model: str, key: str = "", language: str = "", timeout: float = 30.0):
        self.url = url.rstrip("/")
        self.model = model
        self.language = language
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        self.http = httpx.AsyncClient(headers=headers, timeout=timeout)

    def segment(self) -> Segment:
        return Segment(self)

    async def transcribe(self, pcm: np.ndarray) -> str:
        data = {"model": self.model, "response_format": "json"}
        if self.language:
            data["language"] = self.language
        try:
            r = await self.http.post(f"{self.url}/audio/transcriptions", data=data,
                                     files={"file": ("speech.wav", wav16k(pcm), "audio/wav")})
            r.raise_for_status()
            return (r.json().get("text") or "").strip()
        except Exception as err:
            logger.warning("transcription failed: %s", err)
            return ""

    async def close(self) -> None:
        await self.http.aclose()
