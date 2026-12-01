"""Turns she starts herself. Opt-in per person, quiet hours, a daily cap, a minimum gap."""
from __future__ import annotations

import asyncio
import logging
import random
import time

import discord

logger = logging.getLogger("kitten.nudges")
IDLE_BEFORE_NUDGE_S = 3 * 3600        # don't nudge someone you were just talking to
GAME_NUDGE_GAP_S = 2 * 3600
STILL_PLAYING_AFTER_S = 30 * 60       # "still on Minecraft?" only once they've settled in
TALKING_S = 10 * 60                   # mid-conversation, she just talks; no game comments
GLANCE_CHANCE = 0.15                  # per look, so she comments when she feels like it


class Watch:
    """What each person is playing and since when. Fed by presence events and the slow loop."""

    def __init__(self):
        self.since: dict[int, tuple[str, float]] = {}

    def seen(self, user_id: int, game: str | None, now: float | None = None) -> bool:
        """Record what they're playing now. True when it's a game that just started."""
        now = now or time.time()
        was = self.since.get(user_id)
        if not game:
            self.since.pop(user_id, None)
            return False
        if was and was[0] == game:
            return False
        self.since[user_id] = (game, now)
        return True

    def minutes(self, user_id: int, now: float | None = None) -> int:
        game = self.since.get(user_id)
        return int(((now or time.time()) - game[1]) // 60) if game else 0


def may_glance(cfg, person, memory, watch: Watch, *, on_call: bool, now: float | None = None,
               roll: float | None = None) -> str | None:
    """The game she'd comment on during a slow look, or None. Same caps as every nudge."""
    now = now or time.time()
    playing = watch.since.get(person.user_id)
    if not playing or on_call or now - person.last_seen < TALKING_S:
        return None
    if now - playing[1] < STILL_PLAYING_AFTER_S:
        return None
    if not may_nudge(cfg, person, memory, activity=playing[0], now=now):
        return None
    return playing[0] if (random.random() if roll is None else roll) < GLANCE_CHANCE else None


def may_nudge(cfg, person, memory, *, activity: str | None = None, now: float | None = None) -> bool:
    now = now or time.time()
    if not person.nudges or person.quiet(now):
        return False
    if memory.nudges_today(person.user_id) >= cfg.nudge_max_per_day:
        return False
    gap = GAME_NUDGE_GAP_S if activity else cfg.nudge_min_gap_h * 3600
    if now - person.last_nudge < gap:
        return False
    return activity is not None or now - person.last_seen > IDLE_BEFORE_NUDGE_S


async def maybe_nudge(bot, user_id: int, *, activity: str | None = None, minutes: int = 0) -> bool:
    heart = bot.heart
    person = heart.memory.person(user_id)
    if not may_nudge(bot.cfg, person, heart.memory, activity=activity):
        return False
    try:
        user = bot.get_user(user_id) or await bot.fetch_user(user_id)
        text = await heart.opener(person, activity, minutes)
        if not text:
            return False
        dm = await user.create_dm()
        view = None
        if person.calls and not activity and random.random() < 0.25 and not bot.phone.busy:
            from .commands import CallMeView
            view = CallMeView(bot)
        from . import render
        from .voice.note import wants_note
        as_note = view is None and bool(bot.voices.backends) and wants_note(person)
        if not (as_note and await bot.send_note(dm, person, text)):
            as_note = False
            await bot.send_texts(dm, text, view=view)
        heart.memory.say(dm.id, user_id, "assistant", text, render.NOTE if as_note else render.TEXT)
        heart.memory.nudged(user_id)
        logger.info("nudged %s%s", person.name, f" about {activity} ({minutes} min in)" if activity else "")
        return True
    except discord.Forbidden:
        logger.info("%s has DMs closed to me; turning their nudges off", person.name)
        heart.memory.set(user_id, nudges=0)
    except Exception as err:
        logger.warning("nudge to %s failed: %s", person.name, err)
    return False


async def nudge_loop(bot) -> None:
    await bot.wait_until_ready()
    while not bot.is_closed():
        await asyncio.sleep(bot.cfg.nudge_every_s * random.uniform(0.7, 1.3))
        for person in bot.heart.memory.people():
            if bot.cfg.allows(person.user_id) and random.random() < 0.35:
                await maybe_nudge(bot, person.user_id)


async def watch_loop(bot) -> None:
    """Every 30-60 s, look at what friends are playing; now and then say something about it."""
    await bot.wait_until_ready()
    while not bot.is_closed():
        await asyncio.sleep(bot.cfg.watch_every_s * random.uniform(0.67, 1.33))
        for person in bot.heart.memory.people():
            if not bot.cfg.allows(person.user_id):
                continue
            game = bot.activity_of(person.user_id)
            if bot.watch.seen(person.user_id, game):
                logger.info("%s is playing %s", person.name, game)
            call = bot.phone.call
            on_call = call is not None and call.user_id == person.user_id
            if may_glance(bot.cfg, person, bot.heart.memory, bot.watch, on_call=on_call):
                await maybe_nudge(bot, person.user_id, activity=game,
                                  minutes=bot.watch.minutes(person.user_id))
