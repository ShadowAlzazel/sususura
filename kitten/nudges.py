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


async def maybe_nudge(bot, user_id: int, *, activity: str | None = None, minutes: int = 0,
                      follow_up=None) -> bool:
    """follow_up: a dated episode that's over; she asks how it went."""
    heart = bot.heart
    person = heart.memory.person(user_id)
    if not may_nudge(bot.cfg, person, heart.memory, activity=activity):
        return False
    try:
        user = bot.get_user(user_id) or await bot.fetch_user(user_id)
        meta: dict = {}
        text = await heart.opener(person, activity, minutes, meta=meta, follow_up=follow_up)
        if not text:
            return False
        dm = await user.create_dm()
        view = None
        if person.calls and not activity and random.random() < 0.25 and not bot.phone.busy:
            from .commands import CallMeView
            view = CallMeView(bot)
        from . import render
        from .voice.note import wants_note
        as_note = view is None and bool(bot.voices.backends) and wants_note(person, share=bot.cfg.tuning.voice_note_share)
        if not (as_note and await bot.send_note(dm, person, text)):
            as_note = False
            await bot.send_texts(dm, text, view=view)
        heart.memory.say(dm.id, user_id, "assistant", text, render.NOTE if as_note else render.TEXT,
                         kind="nudge", activity=activity, **meta)
        heart.memory.nudged(user_id)
        if follow_up:
            heart.memory.followed_up(follow_up["id"])
        logger.info("nudged %s%s", person.name, f" about {activity} ({minutes} min in)" if activity
                    else f" to ask about {follow_up['text']}" if follow_up else "")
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

