"""Ears on a call: opus packets in (DAVE-decrypted here), finished utterances out.

Ported from Seraphim's surfaces/discord/sink.py. The one change: since March 2026
every call is DAVE end-to-end encrypted, and discord-ext-voice-recv only removes
the transport layer. So this sink asks for opus, decrypts the DAVE layer with the
voice connection's own davey session, then decodes.
"""
from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Awaitable, Callable

import numpy as np

logger = logging.getLogger("kitten.sink")

try:
    from discord.ext import voice_recv
    _SinkBase = voice_recv.AudioSink
    VOICE_AVAILABLE, VOICE_IMPORT_ERROR = True, ""
except Exception as _err:                                    # pragma: no cover
    class _SinkBase:                                         # type: ignore[no-redef]
        pass
    voice_recv = None                                        # type: ignore[assignment]
    VOICE_AVAILABLE, VOICE_IMPORT_ERROR = False, f"{type(_err).__name__}: {_err}"

try:
    import davey
    _AUDIO = davey.MediaType.audio
except Exception:                                            # pragma: no cover
    davey = None
    _AUDIO = None

CHANNELS_IN = 2
DECIM = 3                    # 48000 / 16000
EMPTY = np.zeros(0, dtype=np.float32)
OPUS_SILENCE = b"\xf8\xff\xfe"
FRAME_16K = 320              # 20 ms at 16 kHz
VOICED_RMS = 0.01            # about -40 dBFS; quieter frames don't count toward a barge-in


@dataclass
class Speaker:
    id: int
    name: str


@dataclass
class _State:
    speaker: Speaker
    decoder: object
    segment: object
    chunks: list[bytes] = field(default_factory=list)
    residual: np.ndarray = field(default_factory=lambda: EMPTY)
    last_packet: float = 0.0
    last_voice: float = 0.0
    fed: int = 0
    total: int = 0
    parts: list[str] = field(default_factory=list)
    armed: bool = False
    finalizing: bool = False
    announced: bool = False
    voiced: float = 0.0          # seconds of loud audio in this burst, for barge-in
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


def dave_session(vc):
    """The davey session of a connected voice client, or None when the call isn't E2EE."""
    conn = getattr(vc, "_connection", None)
    sess = getattr(conn, "dave_session", None)
    if sess is None or not getattr(conn, "dave_protocol_version", 0):
        return None
    return sess if getattr(sess, "ready", False) else None


def davey_problem(version: str | None) -> str:
    """'' when this davey works with discord.py 2.7, else what to do about it."""
    if version is None:
        return "pip install 'davey>=0.1.4,<0.2'  (calls fail without it since Mar 2026)"
    major_minor = tuple(int(x) for x in version.split(".")[:2] if x.isdigit())
    if major_minor >= (0, 2):
        return (f"davey {version} never becomes ready under discord.py 2.7 (calls are silent both "
                "ways): pip install 'davey>=0.1.4,<0.2'")
    return ""


def dave_expected(vc) -> bool:
    """The call is E2EE, whether or not the session is ready yet."""
    conn = getattr(vc, "_connection", None)
    return bool(getattr(conn, "dave_protocol_version", 0))


def describe_dave(vc) -> str:
    """One line on the call's DAVE state, for the logs."""
    conn = getattr(vc, "_connection", None)
    sess = getattr(conn, "dave_session", None)
    if sess is None:
        return f"protocol={getattr(conn, 'dave_protocol_version', '?')} session=none"
    bits = [f"protocol={getattr(conn, 'dave_protocol_version', '?')}",
            f"ready={getattr(sess, 'ready', '?')}"]
    for name in ("status", "epoch"):
        try:
            bits.append(f"{name}={getattr(sess, name)}")
        except Exception as err:                             # pragma: no cover
            bits.append(f"{name}=<{type(err).__name__}>")
    try:
        bits.append(f"users={len(sess.get_user_ids())}")
    except Exception:
        pass
    return " ".join(bits)


def open_dave(sess, user_id: int, opus: bytes) -> bytes | None:
    """DAVE frame -> plain opus. None means drop the packet."""
    if sess is None:
        return opus
    try:
        return sess.decrypt(user_id, _AUDIO, opus)
    except Exception:
        try:
            return opus if sess.can_passthrough(user_id) else None
        except Exception:
            return None


class CallSink(_SinkBase):
    def __init__(self, *, vc, ear, cfg, listen_to: set[int],
                 on_utterance: Callable[[Speaker, str], Awaitable[None]],
                 on_speech_start: Callable[[Speaker], Awaitable[None]] | None = None,
                 loop: asyncio.AbstractEventLoop | None = None):
        super().__init__()
        self.vc = vc
        self.ear = ear
        self.listen_to = listen_to            # only allow-listed people are heard
        self.on_utterance = on_utterance
        self.on_speech_start = on_speech_start
        self.loop = loop or asyncio.get_event_loop()
        self._states: dict[int, _State] = {}
        self._lock = threading.Lock()
        self._task: asyncio.Task | None = None
        self._spawned: set[asyncio.Task] = set()
        self._closed = False
        self.tick = cfg.tick_ms / 1000
        self.partial = cfg.partial_ms / 1000
        self.endpoint = cfg.endpoint_ms / 1000
        self.min_samples = int(cfg.min_utterance_ms / 1000 * 16_000)
        self.barge_after = cfg.barge_in_ms / 1000
        self.grace = cfg.join_grace_ms / 1000
        self._calm_until: dict[int, float] = {}   # user id -> no barge-in before this
        self.dropped = 0
        self.stats: Counter = Counter()       # where call audio stops, by stage
        self.last_error = ""
        self._logged: dict = {}
        self._log_at = 0.0

    # ---------------------------------------------------- discord's thread --

    def wants_opus(self) -> bool:
        return True

    def write(self, user, data) -> None:
        self.stats["packets"] += 1
        if user is None:
            self.stats["no_user"] += 1
            return
        if getattr(user, "bot", False) or user.id not in self.listen_to:
            self.stats["not_listened"] += 1
            return
        raw = data.opus
        if not raw or raw == OPUS_SILENCE:
            self.stats["silence"] += 1
            return
        sess = dave_session(self.vc)
        if sess is None and dave_expected(self.vc):
            self.stats["dave_not_ready"] += 1             # still encrypted: noise, not speech
            self.dropped += 1
            return
        opus = open_dave(sess, user.id, raw)
        if opus is None:
            self.stats["dave_dropped"] += 1
            self.dropped += 1
            return
        self.stats["dave_off" if sess is None else "passthrough" if opus is raw else "decrypted"] += 1
        st = self._states.get(user.id)
        if st is None:
            from discord.opus import Decoder
            st = _State(Speaker(user.id, user.display_name or str(user)), Decoder(), self.ear.segment())
            self._states[user.id] = st
        try:
            pcm = st.decoder.decode(opus, fec=False)
        except Exception as err:
            self.stats["decode_failed"] += 1
            self.last_error = f"{type(err).__name__}: {err}"
            self.dropped += 1
            return
        self.stats["decoded"] += 1
        now = time.monotonic()
        with self._lock:
            st.chunks.append(pcm)
        if now - st.last_packet > 0.5:
            st.announced, st.voiced = False, 0.0
        st.last_packet = now

    def cleanup(self) -> None:
        self._closed = True
        try:
            self.loop.call_soon_threadsafe(self._cancel)
        except RuntimeError:
            pass

    def _cancel(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()

    # ---------------------------------------------------------- async side --

    def joined(self, user_id: int, now: float | None = None) -> None:
        """They just came in: their join sound mustn't cut her greeting off."""
        self._calm_until[user_id] = (time.monotonic() if now is None else now) + self.grace

    def _spawn(self, coro) -> None:
        t = self.loop.create_task(coro)
        self._spawned.add(t)
        t.add_done_callback(self._spawned.discard)

    def start(self) -> None:
        if self._task is None:
            self._task = self.loop.create_task(self._run(), name="sink-tick")

    async def stop(self) -> None:
        self._closed = True
        self._cancel()
        for st in self._states.values():
            await st.segment.close()
        self._states.clear()

    async def _run(self) -> None:
        try:
            while not self._closed:
                await asyncio.sleep(self.tick)
                now = time.monotonic()
                self.report(now)
                for st in list(self._states.values()):
                    try:
                        await self._service(st, now)
                    except Exception:
                        logger.exception("sink failed for %s", st.speaker.name)
        except asyncio.CancelledError:
            pass

    def report(self, now: float, every: float = 5.0) -> bool:
        """Log the audio counters every few seconds while they change."""
        if now - self._log_at < every or self.stats == self._logged:
            return False
        self._log_at, self._logged = now, Counter(self.stats)
        logger.info("ears %s | dave %s%s", dict(self.stats), describe_dave(self.vc),
                    f" | last error {self.last_error}" if self.last_error else "")
        return True

    async def _service(self, st: _State, now: float) -> None:
        pcm = self._drain(st)
        if pcm.size:
            st.voiced += voiced_seconds(pcm)
            if (not st.announced and st.voiced >= self.barge_after
                    and now >= self._calm_until.get(st.speaker.id, 0.0)):
                st.announced = True
                if self.on_speech_start:
                    self._spawn(self.on_speech_start(st.speaker))
            st.armed, st.last_voice = True, now
            st.fed += pcm.size
            st.total += pcm.size
            await st.segment.feed(pcm)
        if not st.armed:
            return
        quiet = now - st.last_voice
        if st.fed and quiet >= self.partial and not st.finalizing:
            st.fed = 0
            self._spawn(self._flush(st, final=False))
        if quiet >= self.endpoint and not st.finalizing:
            st.finalizing, st.armed, st.fed = True, False, 0
            self._spawn(self._flush(st, final=True))

    async def _flush(self, st: _State, *, final: bool) -> None:
        async with st.lock:                       # FIFO: partials land before the final
            text = await st.segment.flush()
            if text:
                st.parts.append(text)
            if not final:
                return
            whole = " ".join(st.parts).strip()
            short = st.total < self.min_samples
            st.parts.clear()
            st.total = 0
            st.finalizing = False
            if whole and not short:
                logger.info("heard %s: %r", st.speaker.name, whole)
                await self.on_utterance(st.speaker, whole)

    def _drain(self, st: _State) -> np.ndarray:
        with self._lock:
            if not st.chunks:
                return EMPTY
            raw = b"".join(st.chunks)
            st.chunks.clear()
        return downsample(raw, st)


def voiced_seconds(pcm: np.ndarray) -> float:
    """Seconds of 16 kHz audio loud enough to be someone talking, in 20 ms frames."""
    n = pcm.size // FRAME_16K
    if n == 0:
        return 0.0
    frames = pcm[: n * FRAME_16K].reshape(n, FRAME_16K)
    rms = np.sqrt((frames.astype(np.float64) ** 2).mean(axis=1))
    return int((rms >= VOICED_RMS).sum()) * FRAME_16K / 16_000


def downsample(raw: bytes, st) -> np.ndarray:
    """48k stereo s16 -> 16k mono float32, carrying the remainder (no click per packet)."""
    a = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    a = a[: a.size - (a.size % CHANNELS_IN)]
    if a.size == 0:
        return EMPTY
    mono = a.reshape(-1, CHANNELS_IN).mean(axis=1)
    if st.residual.size:
        mono = np.concatenate([st.residual, mono])
    n = (mono.size // DECIM) * DECIM
    st.residual = mono[n:]
    if n == 0:
        return EMPTY
    return mono[:n].reshape(-1, DECIM).mean(axis=1).astype(np.float32)
