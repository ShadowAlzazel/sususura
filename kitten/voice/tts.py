"""Her voices. Four backends, one shape: text in, (int16 mono pcm, sample rate) out."""
from __future__ import annotations

import asyncio
import io
import logging
import uuid
import wave
from pathlib import Path
from typing import Protocol

import httpx
import numpy as np

from . import speakers

logger = logging.getLogger("kitten.tts")

DISCORD_SR = 48_000


class VoiceError(RuntimeError):
    pass


class Voice(Protocol):
    name: str
    async def speak(self, text: str, voice_id: str) -> tuple[np.ndarray, int]: ...
    async def close(self) -> None: ...


def decode_wav(data: bytes) -> tuple[np.ndarray, int]:
    with wave.open(io.BytesIO(data), "rb") as wf:
        sr, ch, width = wf.getframerate(), wf.getnchannels(), wf.getsampwidth()
        raw = wf.readframes(wf.getnframes())
    if width != 2:
        raise VoiceError(f"expected 16-bit wav, got {width * 8}-bit")
    a = np.frombuffer(raw, dtype="<i2")
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1).astype("<i2")
    return a, sr


def to_discord(pcm: np.ndarray, sr: int) -> bytes:
    """int16 mono at any rate -> 48 kHz stereo s16le, what discord.PCMAudio plays."""
    if pcm.size == 0:
        return b""
    x = pcm.astype(np.float32)
    if sr != DISCORD_SR:
        n = int(round(x.size * DISCORD_SR / sr))
        x = np.interp(np.linspace(0, x.size - 1, n), np.arange(x.size), x)
    s = np.clip(x, -32768, 32767).astype("<i2")
    return np.repeat(s, 2).tobytes()


class _Http:
    def __init__(self, base: str, headers: dict | None = None, timeout: float = 60.0):
        self.base = base.rstrip("/")
        self.http = httpx.AsyncClient(headers=headers or {}, timeout=timeout)

    async def close(self) -> None:
        await self.http.aclose()

    async def _ok(self, r: httpx.Response) -> bytes:
        if r.status_code >= 400:
            raise VoiceError(f"{self.name} {r.status_code}: {r.text[:200]}")   # type: ignore[attr-defined]
        return r.content


class Kokoro(_Http):
    """Kokoro-FastAPI, or any OpenAI-compatible /audio/speech."""
    name = "kokoro"

    def __init__(self, url: str, key: str = "", model: str = "kokoro"):
        super().__init__(url, {"Authorization": f"Bearer {key or 'not-needed'}"})
        self.model = model

    async def speak(self, text: str, voice_id: str) -> tuple[np.ndarray, int]:
        r = await self.http.post(f"{self.base}/audio/speech", json={
            "model": self.model, "input": text, "voice": voice_id or "af_bella",
            "response_format": "wav"})
        return decode_wav(await self._ok(r))


class Sovits(_Http):
    """GPT-SoVITS api_v2 (upstream api_v2.py, MIT).

    voice_id is a speaker folder in SPEAKERS_DIR (character.json + references/emotions.json),
    or a reference clip path on the server. A speaker's weights are loaded only when they change.
    """
    name = "sovits"

    def __init__(self, url: str, ref: dict, speakers_dir: Path | None = None,
                 base_dir: Path | None = None):
        super().__init__(url, timeout=120.0)
        self.ref = ref
        self.speakers_dir = speakers_dir
        self.base_dir = base_dir
        self.loaded: dict[str, str] = {}               # "gpt"/"sovits" -> weights path on the server
        self._lock = asyncio.Lock()                    # a weight swap and its /tts stay together

    def _body(self, text: str, voice_id: str) -> tuple[dict, speakers.Speaker | None]:
        lang = self.ref.get("text_lang", "en")
        if voice_id and self.speakers_dir and not voice_id.lower().endswith(".wav"):
            try:
                spk = speakers.load(self.speakers_dir, voice_id, self.base_dir)
            except speakers.SpeakerError as err:
                raise VoiceError(str(err)) from None
            return {"text": text, "text_lang": lang, "ref_audio_path": str(spk.ref_audio),
                    "prompt_text": spk.prompt_text, "prompt_lang": spk.prompt_lang,
                    "media_type": "wav", "streaming_mode": False}, spk
        body = {
            "text": text,
            "text_lang": lang,
            "ref_audio_path": voice_id or self.ref.get("ref_audio_path", ""),
            "prompt_text": self.ref.get("prompt_text", ""),
            "prompt_lang": self.ref.get("prompt_lang", "en"),
            "media_type": "wav",
            "streaming_mode": False,
        }
        if not body["ref_audio_path"]:
            raise VoiceError("sovits needs a voice: /voice sovits voice_id:<speaker folder>")
        return body, None

    async def _use(self, kind: str, path: Path | None) -> None:
        if path is None or self.loaded.get(kind) == str(path):
            return
        r = await self.http.get(f"{self.base}/set_{kind}_weights", params={"weights_path": str(path)})
        await self._ok(r)
        self.loaded[kind] = str(path)

    async def speak(self, text: str, voice_id: str) -> tuple[np.ndarray, int]:
        body, spk = self._body(text, voice_id)
        async with self._lock:
            if spk:
                await self._use("gpt", spk.gpt_weights)
                await self._use("sovits", spk.sovits_weights)
            r = await self.http.post(f"{self.base}/tts", json=body)
            return decode_wav(await self._ok(r))


class Amika:
    """OpenAmika's voice server (vendor/tts-engine): Socket.IO, tts_request_gateway -> audio_ready."""
    name = "amika"

    def __init__(self, url: str, language: str = "English"):
        self.url = url
        self.language = language
        self.sio = None
        self._waiting: dict[str, asyncio.Future] = {}
        self._lock = asyncio.Lock()

    async def _connect(self):
        if self.sio is not None and self.sio.connected:
            return self.sio
        import socketio                                   # python-socketio[asyncio_client]
        sio = socketio.AsyncClient(reconnection=True)

        @sio.on("audio_ready")
        async def _ready(msg):
            fut = self._waiting.pop(msg.get("task_id", ""), None)
            if fut and not fut.done():
                fut.set_result(msg)

        @sio.on("error")
        async def _error(msg):
            fut = self._waiting.pop((msg or {}).get("task_id", ""), None)
            if fut and not fut.done():
                fut.set_exception(VoiceError(f"amika: {msg.get('error')}"))

        await sio.connect(self.url, wait_timeout=10)
        self.sio = sio
        return sio

    async def speak(self, text: str, voice_id: str) -> tuple[np.ndarray, int]:
        async with self._lock:
            sio = await self._connect()
        task = uuid.uuid4().hex
        fut = asyncio.get_running_loop().create_future()
        self._waiting[task] = fut
        await sio.emit("tts_request_gateway", {
            "task_id": task, "turn_id": f"kitten-{task[:8]}", "text": text,
            "character_id": voice_id or "MekaHime_Amika", "audio_format": "wav",
            "language": self.language})
        try:
            msg = await asyncio.wait_for(fut, timeout=60)
        finally:
            self._waiting.pop(task, None)
        return decode_wav(bytes(msg["audio"]))

    async def close(self) -> None:
        if self.sio is not None:
            await self.sio.disconnect()


class ElevenLabs(_Http):
    name = "elevenlabs"
    SR = 24_000

    def __init__(self, key: str, model: str = "eleven_flash_v2_5"):
        super().__init__("https://api.elevenlabs.io/v1", {"xi-api-key": key})
        self.model = model

    async def speak(self, text: str, voice_id: str) -> tuple[np.ndarray, int]:
        if not voice_id:
            raise VoiceError("elevenlabs needs a voice_id")
        r = await self.http.post(
            f"{self.base}/text-to-speech/{voice_id}",
            params={"output_format": f"pcm_{self.SR}"},
            json={"text": text, "model_id": self.model})
        return np.frombuffer(await self._ok(r), dtype="<i2"), self.SR


KOKORO_VOICES = ("af_bella", "af_sky", "af_heart", "af_nicole", "jf_alpha", "zf_xiaoxiao",
                 "af_bella+af_sky", "af_bella+jf_alpha")


class Voices:
    """The voice backends this install has, and who gets which."""

    def __init__(self, cfg, dress_voices: dict, sovits_ref: dict):
        self.speakers_dir = getattr(cfg, "speakers_dir", None)
        self.backends: dict[str, Voice] = {}
        if cfg.kokoro_url:
            self.backends["kokoro"] = Kokoro(cfg.kokoro_url)
        if cfg.sovits_url:
            self.backends["sovits"] = Sovits(cfg.sovits_url, sovits_ref, cfg.speakers_dir,
                                             cfg.weights_dir / "base")
        if cfg.amika_url:
            self.backends["amika"] = Amika(cfg.amika_url)
        if cfg.elevenlabs_key:
            self.backends["elevenlabs"] = ElevenLabs(cfg.elevenlabs_key)
        self.defaults = dress_voices
        self.default = cfg.default_voice if cfg.default_voice in self.backends \
            else next(iter(self.backends), "")

    def pick(self, backend: str | None, voice_id: str | None) -> tuple[Voice | None, str]:
        name = backend if backend in self.backends else self.default
        if not name:
            return None, ""
        return self.backends[name], voice_id or self.defaults.get(name, "")

    def suggest(self, backend: str | None, typed: str = "", limit: int = 25) -> list[str]:
        """voice_id choices for /voice: speaker folders for sovits/amika, a few Kokoro voices."""
        if backend in ("sovits", "amika"):
            names = speakers.ids(Path(self.speakers_dir)) if self.speakers_dir else []
        elif backend == "kokoro":
            names = list(KOKORO_VOICES)
        else:
            names = []
        default = self.defaults.get(backend or "", "")
        if default and default not in names:
            names.insert(0, default)
        typed = typed.strip().lower()
        return [n for n in names if typed in n.lower()][:limit]

    async def smoke(self, line: str, timeout: float = 180.0,
                    every_voice: bool = False) -> list[tuple[str, bool, str]]:
        """--check: each engine really speaks one line (every_voice: every speaker folder too).
        Mocked tests can't see a broken server."""
        rows = []
        for name, voice in self.backends.items():
            if name == "elevenlabs":
                rows.append((f"voice {name}", True, "not tried (every line costs credits)"))
                continue
            first = self.defaults.get(name) or next(iter(self.suggest(name)), "")
            vids = self.suggest(name, limit=100) if every_voice and name in ("sovits", "amika") else []
            for vid in vids or [first]:
                rows.append(await self._speak_row(name, voice, vid, line, timeout))
        return rows

    @staticmethod
    async def _speak_row(name, voice, vid, line, timeout) -> tuple[str, bool, str]:
        try:
            pcm, sr = await asyncio.wait_for(voice.speak(line, vid), timeout)
            ok = pcm.size > 0
            note = f"{vid or 'default'}: {pcm.size / sr:.1f}s of audio" if ok else f"{vid}: no audio"
        except Exception as err:
            ok, note = False, f"{vid or 'default'}: {type(err).__name__}: {err}"[:240]
        return (f"voice {name}", ok, note)

    async def close(self) -> None:
        for v in self.backends.values():
            try:
                await v.close()
            except Exception:
                pass
