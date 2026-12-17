"""The Discord surface: DMs and mentions in, texts out; calls; turns she starts herself."""
from __future__ import annotations

import asyncio
import logging
import time

import aiohttp
import discord
import httpx

from . import render
from .brain import BrainError
from .heart import Heart
from .idle import Watch
from .voice import note as voice_note
from .voice.call import Phone

logger = logging.getLogger("kitten.bot")
# people send three messages in a row; CONFIG.toml [tuning] debounce_s answers them together
STRANGER_REPEAT_S = 3600


class Kitten(discord.Client):
    def __init__(self, cfg, heart: Heart, voices, ear):
        intents = discord.Intents.default()
        intents.dm_messages = True
        intents.voice_states = True
        intents.members = cfg.presence      # privileged; only needed to see games
        intents.presences = cfg.presence
        super().__init__(intents=intents)
        self.cfg = cfg
        self.heart = heart
        self.voices = voices
        self.phone = Phone(self, heart, voices, ear, cfg)
        self._pending: dict[int, list[discord.Message]] = {}
        self._timers: dict[int, asyncio.Task] = {}
        self._locks: dict[int, asyncio.Lock] = {}
        self._strangers: dict[int, float] = {}
        self._last_in: dict[int, int] = {}         # channel -> newest message id seen there
        self.watch = Watch()
        from .commands import build_tree
        from .doctor import commit
        self.tree = build_tree(self)
        self.commit = commit()

    async def setup_hook(self) -> None:
        await self.tree.sync()
        from .idle import idle_loop
        from .nudges import nudge_loop
        self._loops = [self.loop.create_task(nudge_loop(self), name="nudges"),
                       self.loop.create_task(idle_loop(self), name="idle")]
        from .doctor import start as start_doctor
        self.doctor = await start_doctor(self, self.cfg.doctor_port)

    async def close(self) -> None:
        for task in getattr(self, "_loops", ()):
            task.cancel()
        if getattr(self, "doctor", None):
            await self.doctor.cleanup()
            self.doctor = None
        await super().close()

    async def on_ready(self) -> None:
        dress = self.heart.wardrobe.latest
        logger.info("%s (%s) is awake as %s; voices: %s", self.user, self.user.id, dress.tag,
                    ", ".join(self.voices.backends) or "none (text only)")
        await self.change_presence(activity=discord.CustomActivity(name="napping on your keyboard"))

    # ------------------------------------------------------------- helpers

    @property
    def home(self) -> discord.Guild | None:
        return self.get_guild(self.cfg.home_guild_id)

    async def home_member(self, user_id: int) -> discord.Member | None:
        g = self.home
        if g is None:
            return None
        m = g.get_member(user_id)
        if m is None:
            try:
                m = await g.fetch_member(user_id)
            except discord.HTTPException:
                return None
        return m

    def activity_of(self, user_id: int) -> str | None:
        g = self.home
        m = g.get_member(user_id) if g else None
        for a in (m.activities if m else ()):
            if a.type == discord.ActivityType.playing and a.name:
                return a.name
        return None

    async def send_texts(self, channel, reply: str, *, view: discord.ui.View | None = None,
                         reply_to: discord.Message | None = None) -> None:
        msgs = render.texts(reply, self.cfg.tuning.texts_per_reply)
        for i, m in enumerate(msgs):
            if i:
                async with channel.typing():
                    await asyncio.sleep(render.typing_delay(m))
            last = i == len(msgs) - 1
            await channel.send(m, view=view if last and view else discord.utils.MISSING,
                               reference=reply_to if i == 0 and reply_to else discord.utils.MISSING,
                               allowed_mentions=discord.AllowedMentions.none())

    async def send_note(self, channel, person, text: str) -> bool:
        """Say it as a Discord voice message. False means send it as text instead."""
        words = render.speakable(text)
        voice, voice_id = self.voices.pick(person.voice, person.voice_id)
        if not words or voice is None:
            return False
        try:
            async with channel.typing():
                pcm, sr = await voice.speak(words, voice_id)
                vn = await asyncio.to_thread(voice_note.make, pcm, sr)
            route = discord.http.Route("POST", "/channels/{channel_id}/messages", channel_id=channel.id)
            await self.http.request(route, form=voice_note.upload_form(vn))
        except Exception as err:
            logger.warning("voice note to %s failed, texting instead: %s", person.name, err)
            return False
        logger.info("voice note to %s (%.1fs)", person.name, vn.seconds)
        return True

    # ------------------------------------------------------------- messages

    async def look(self, batch: list[discord.Message]) -> tuple[list[tuple[str, bytes]], int]:
        """The pictures in a burst of messages: (media type, bytes) she can see, and how many she can't."""
        found = [a for m in batch for a in pictures_in(m)]
        if not self.cfg.see_pictures:
            return [], len(found)
        seen: list[tuple[str, bytes]] = []
        for a in found[:render.MAX_PICTURES]:
            smaller = render.picture_url(a.proxy_url, a.width, a.height)
            try:
                data = await (self.http.get_from_cdn(smaller) if smaller else a.read())
            except (discord.HTTPException, aiohttp.ClientError, asyncio.TimeoutError) as err:
                logger.warning("couldn't fetch picture %s: %s", a.filename, err)
                continue
            kind = render.picture_type(data)
            if kind and len(data) <= render.PICTURE_BYTES:
                seen.append((kind, data))
        return seen, len(found) - len(seen)

    async def on_message(self, msg: discord.Message) -> None:
        self._last_in[msg.channel.id] = msg.id      # discord.py doesn't track this for DMs
        if msg.author.bot or not (msg.content.strip() or pictures_in(msg)):
            return
        dm = isinstance(msg.channel, discord.DMChannel)
        mentioned = self.user in msg.mentions or (
            msg.reference and isinstance(msg.reference.resolved, discord.Message)
            and msg.reference.resolved.author == self.user)
        if not (dm or mentioned):
            return
        if not self.cfg.allows(msg.author.id):
            await self._stranger(msg, dm)
            return
        self._pending.setdefault(msg.channel.id, []).append(msg)
        old = self._timers.get(msg.channel.id)
        if old and not old.done():
            old.cancel()
        self._timers[msg.channel.id] = asyncio.create_task(self._after_pause(msg.channel.id))

    async def _after_pause(self, place: int) -> None:
        try:
            await asyncio.sleep(self.cfg.tuning.debounce_s)
        except asyncio.CancelledError:
            return
        lock = self._locks.setdefault(place, asyncio.Lock())
        async with lock:
            batch = self._pending.pop(place, [])
            if batch:
                await self._answer(batch)

    async def _answer(self, batch: list[discord.Message]) -> None:
        first = batch[-1]
        channel, author = first.channel, first.author
        server = not isinstance(channel, discord.DMChannel)
        text = "\n".join(w for w in (_clean(m, self.user) for m in batch) if w)
        pictures, unseen = await self.look(batch)
        if unseen:
            text = f"{text} {render.picture_mark(unseen, seen=False)}".strip()
        person = self.heart.meet(author.id, getattr(author, "display_name", author.name))
        if not server:
            self.heart.memory.set(author.id, dm_channel=channel.id)
        as_note = not server and bool(self.voices.backends) and voice_note.wants_note(person, share=self.cfg.tuning.voice_note_share)
        try:
            async with channel.typing():
                reply = await self.heart.say_once(person, channel.id, text, server=server,
                                                  medium=render.NOTE if as_note else render.TEXT,
                                                  activity=self.activity_of(author.id),
                                                  pictures=pictures)
        except BrainError as err:
            logger.error("brain: %s", err)
            await channel.send("*(mrrp... my brain lagged, try again in a sec)*")
            return
        emoji, reply = render.reaction(reply)
        if emoji:
            try:
                await first.add_reaction(emoji)
            except discord.HTTPException as err:          # not an emoji Discord knows
                logger.info("couldn't react %s: %s", emoji, err)
                reply = reply or emoji
        # something landed after their last message (her earlier answer, someone else): point at theirs
        reply_to = first if self._last_in.get(channel.id, first.id) != first.id else None
        if reply and not (as_note and await self.send_note(channel, person, reply)):
            await self.send_texts(channel, reply, reply_to=reply_to)

    async def _stranger(self, msg: discord.Message, dm: bool) -> None:
        last = self._strangers.get(msg.author.id, 0)
        if not dm or time.time() - last < STRANGER_REPEAT_S:
            return
        self._strangers[msg.author.id] = time.time()
        await msg.channel.send(
            "hii! i only chat with friends my owner added :3\n"
            f"if that should be you, send them this id: `{msg.author.id}`")

    # ---------------------------------------------------------------- voice

    async def on_voice_state_update(self, member, before, after) -> None:
        if member.bot:
            return
        await self.phone.presence_changed(member)

    # ------------------------------------------------------------- presence

    async def on_presence_update(self, before: discord.Member, after: discord.Member) -> None:
        if not self.cfg.allows(after.id) or after.guild.id != self.cfg.home_guild_id:
            return
        now = self.activity_of(after.id)
        if self.watch.seen(after.id, now):
            logger.info("%s started playing %s", after.display_name, now)
            from .nudges import maybe_nudge
            await maybe_nudge(self, after.id, activity=now)


def pictures_in(msg) -> list:
    """Attachments she could look at (Discord sends them in DMs and mentions without Message Content)."""
    return [a for a in msg.attachments
            if (a.content_type or "").split(";")[0].strip() in render.PICTURE_TYPES]


def _clean(msg: discord.Message, me) -> str:
    return msg.content.replace(f"<@{me.id}>", "").replace(f"<@!{me.id}>", "").strip()


PRESENCE_FLAGS = (1 << 12) | (1 << 13)      # GATEWAY_PRESENCE (or _LIMITED, under 100 servers)
MEMBERS_FLAGS = (1 << 14) | (1 << 15)       # GATEWAY_GUILD_MEMBERS (or _LIMITED)
INTENTS_OFF = ("presence = true, but the Presence and Server Members intents are off in the "
               "Developer Portal; starting without presence (she won't see games)")


def portal_allows_presence(token: str, get=httpx.get) -> bool | None:
    """Are both privileged intents on for her app? None when Discord can't be asked."""
    try:
        r = get("https://discord.com/api/v10/applications/@me",
                headers={"Authorization": f"Bot {token}"}, timeout=10)
        if r.status_code != 200:
            return None
        flags = int(r.json().get("flags") or 0)
    except (httpx.HTTPError, ValueError, TypeError):
        return None
    return bool(flags & PRESENCE_FLAGS) and bool(flags & MEMBERS_FLAGS)


async def start_with_fallback(make, cfg, bots: list, check=portal_allows_presence) -> None:
    """Start her. If presence is on but the portal's privileged intents are off, Discord refuses
    the connection; start without presence instead of staying offline. Asking the portal first
    skips a refused login, which costs a minute; the catch below covers when it can't be asked."""
    if cfg.presence and await asyncio.to_thread(check, cfg.token) is False:
        logger.warning(INTENTS_OFF)
        cfg.presence, cfg.presence_refused = False, True
    bots.append(make())
    try:
        await bots[-1].start(cfg.token)
    except discord.PrivilegedIntentsRequired:
        if not cfg.presence:
            raise
        logger.warning(INTENTS_OFF)
        await bots[-1].close()
        cfg.presence, cfg.presence_refused = False, True
        bots.append(make())
        await bots[-1].start(cfg.token)
