"""Calls. Discord bots can't ring a DM, so a 'call' is a private voice room she opens for you."""
from __future__ import annotations

import asyncio
import logging
import re
import time
from contextlib import aclosing
from dataclasses import dataclass

import discord

from .. import render
from .mouth import Mouth
from .sink import VOICE_AVAILABLE, VOICE_IMPORT_ERROR, CallSink, Speaker

logger = logging.getLogger("kitten.call")


class CallError(RuntimeError):
    pass


@dataclass
class Call:
    user_id: int
    room: discord.VoiceChannel
    vc: object
    sink: CallSink
    mouth: Mouth
    started: float
    empty_since: float | None = None
    gen: asyncio.Task | None = None
    greeted: bool = False


def room_name(dress_name: str, user_name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", user_name.lower()).strip("-")[:20] or "you"
    return f"📞 {dress_name.lower()}-{slug}"


class Phone:
    """One call at a time per server: Discord lets a bot sit in one voice channel per guild."""

    def __init__(self, bot, heart, voices, ear, cfg):
        self.bot, self.heart, self.voices, self.ear, self.cfg = bot, heart, voices, ear, cfg
        self.call: Call | None = None
        self._watch: asyncio.Task | None = None

    @property
    def busy(self) -> bool:
        return self.call is not None

    async def ring(self, member: discord.Member) -> discord.VoiceChannel:
        """Open a room for this person, sit in it, and return it so they can be sent the link."""
        if not VOICE_AVAILABLE:
            raise CallError(f"voice receive isn't installed ({VOICE_IMPORT_ERROR})")
        if self.call and self.call.user_id == member.id:
            return self.call.room
        if self.call:
            raise CallError("busy")
        guild = member.guild
        person = self.heart.meet(member.id, member.display_name)
        dress = self.heart.dress_for(person)

        me = guild.me
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False, connect=False),
            member: discord.PermissionOverwrite(view_channel=True, connect=True, speak=True),
            me: discord.PermissionOverwrite(view_channel=True, connect=True, speak=True,
                                            move_members=True),
        }
        category = guild.get_channel(self.cfg.call_category_id) if self.cfg.call_category_id else None
        room = await guild.create_voice_channel(
            room_name(dress.name, member.display_name), overwrites=overwrites,
            category=category if isinstance(category, discord.CategoryChannel) else None,
            user_limit=2, reason=f"call with {member}")

        from discord.ext import voice_recv
        vc = await room.connect(cls=voice_recv.VoiceRecvClient, self_deaf=False)
        voice, voice_id = self.voices.pick(person.voice, person.voice_id)
        mouth = Mouth(voice, voice_id)
        await mouth.attach(vc)
        sink = CallSink(vc=vc, ear=self.ear, cfg=self.cfg, listen_to={member.id},
                        on_utterance=self._heard, on_speech_start=self._barge_in,
                        loop=asyncio.get_running_loop())
        vc.listen(sink)
        sink.start()
        self.call = Call(member.id, room, vc, sink, mouth, time.time(), empty_since=time.time())
        self._watch = asyncio.create_task(self._watchdog(), name="call-watchdog")
        logger.info("calling %s in #%s (voice: %s)", member, room.name,
                    getattr(voice, "name", "none"))
        if member.voice and member.voice.channel and member.voice.channel.guild == guild:
            try:
                await member.move_to(room)          # already in voice here? just pull them in
            except discord.HTTPException:
                pass
        return room

    async def hang_up(self, reason: str = "") -> None:
        call, self.call = self.call, None
        if call is None:
            return
        logger.info("hanging up (%s)", reason or "asked")
        if call.gen and not call.gen.done():
            call.gen.cancel()
        await call.mouth.close()
        await call.sink.stop()
        try:
            await call.vc.disconnect(force=True)
        except Exception:
            pass
        try:
            await call.room.delete(reason=f"call ended: {reason}")
        except discord.HTTPException:
            pass
        if self._watch and self._watch is not asyncio.current_task():
            self._watch.cancel()

    # --------------------------------------------------------------- events

    async def presence_changed(self, member: discord.Member) -> None:
        """Called on voice state updates: greet on join, start the hang-up clock on leave."""
        call = self.call
        if call is None or member.id != call.user_id:
            return
        inside = member.voice is not None and member.voice.channel == call.room
        if inside:
            if call.empty_since is not None:
                call.sink.joined(member.id)         # just walked in: join sound isn't a barge-in
            call.empty_since = None
            if not call.greeted:
                call.greeted = True
                await asyncio.sleep(0.8)            # let their audio connect first
                await self._respond(member.id, member.display_name, render.JOINED_CALL)
        elif call.empty_since is None:
            call.empty_since = time.time()

    async def _barge_in(self, speaker: Speaker) -> None:
        call = self.call
        if call and call.mouth.speaking:
            logger.info("barge-in: %s started talking, she stops", speaker.name)
            if call.gen and not call.gen.done():
                call.gen.cancel()
            call.mouth.stop()

    async def _heard(self, speaker: Speaker, text: str) -> None:
        await self._respond(speaker.id, speaker.name, text)

    async def _respond(self, user_id: int, name: str, text: str) -> None:
        call = self.call
        if call is None:
            return
        if call.gen and not call.gen.done():
            call.gen.cancel()
        call.gen = asyncio.create_task(self._turn(call, user_id, name, text))

    async def _turn(self, call: Call, user_id: int, name: str, text: str) -> None:
        person = self.heart.meet(user_id, name)
        activity = self.bot.activity_of(user_id)
        sentence = ""
        try:
            async with aclosing(self.heart.reply(person, call.room.id, text, medium=render.VOICE,
                                                 activity=activity)) as stream:
                async for piece in stream:
                    sentence += piece
                    if render.SENTENCE_END.search(sentence):
                        await call.mouth.say(render.speakable(sentence))
                        sentence = ""
            if sentence.strip():
                await call.mouth.say(render.speakable(sentence))
        except asyncio.CancelledError:
            raise
        except Exception as err:
            logger.warning("call turn failed: %s", err)

    async def _watchdog(self) -> None:
        try:
            while self.call:
                await asyncio.sleep(5)
                call = self.call
                if call is None:
                    return
                if call.empty_since and time.time() - call.empty_since > self.cfg.hangup_after_s:
                    await self.hang_up("nobody came" if not call.greeted else "they left")
                    return
        except asyncio.CancelledError:
            pass
