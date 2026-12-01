"""The mouth Seraphim left empty: sentences in, audio out, synthesized one ahead."""
from __future__ import annotations

import asyncio
import io
import logging

from .tts import Voice, to_discord

logger = logging.getLogger("kitten.mouth")
FRAME = 3840            # 20 ms of 48 kHz stereo s16; PCMAudio drops a shorter last frame


def whole_frames(pcm: bytes) -> bytes:
    """Pad with silence so the end of every clip is actually played."""
    short = -len(pcm) % FRAME
    return pcm + b"\0" * short


class Mouth:
    def __init__(self, voice: Voice | None, voice_id: str = ""):
        self.voice = voice
        self.voice_id = voice_id
        self.vc = None
        self._queue: asyncio.Queue[asyncio.Task] = asyncio.Queue()
        self._worker: asyncio.Task | None = None
        self._done: asyncio.Event | None = None

    def use(self, voice: Voice | None, voice_id: str) -> None:
        self.voice, self.voice_id = voice, voice_id

    async def attach(self, vc) -> None:
        self.vc = vc
        if self._worker is None:
            self._worker = asyncio.create_task(self._run(), name="mouth")

    async def say(self, sentence: str) -> None:
        """Start synthesizing now; it plays after whatever is already queued."""
        if not sentence or self.voice is None:
            return
        task = asyncio.create_task(self.voice.speak(sentence, self.voice_id))
        await self._queue.put(task)

    @property
    def speaking(self) -> bool:
        return bool(self.vc and self.vc.is_playing()) or not self._queue.empty()

    def stop(self) -> None:
        """Barge-in: drop everything queued and cut the current clip."""
        while not self._queue.empty():
            self._queue.get_nowait().cancel()
        if self.vc and self.vc.is_playing():
            self.vc.stop()

    async def _run(self) -> None:
        import discord
        loop = asyncio.get_running_loop()
        while True:
            task = await self._queue.get()
            try:
                pcm, sr = await task
            except asyncio.CancelledError:
                if task.cancelled():
                    continue
                raise
            except Exception as err:
                logger.warning("tts failed: %s", err)
                continue
            if not self.vc or not self.vc.is_connected():
                continue
            done = asyncio.Event()
            audio = whole_frames(to_discord(pcm, sr))
            logger.info("playing %.1fs", len(audio) / FRAME * 0.02)

            def after(err, done=done):
                if err:
                    logger.warning("playback failed: %s", err)
                loop.call_soon_threadsafe(done.set)
            self.vc.play(discord.PCMAudio(io.BytesIO(audio)), after=after)
            await done.wait()

    async def close(self) -> None:
        self.stop()
        if self._worker:
            self._worker.cancel()
            self._worker = None
