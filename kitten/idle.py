"""Her idle life. Every 30-60 s she looks around; most looks do nothing. Now and then she
comments on a long game, or thinks, writes a tiny story, or plans something for next time.
Anything she sends goes through the nudge rules; thoughts stay in her journal."""
from __future__ import annotations

import asyncio
import logging
import random
import time

from .nudges import maybe_nudge, may_nudge

logger = logging.getLogger("kitten.idle")
DAY = 86_400
STILL_PLAYING_AFTER_S = 30 * 60       # "still on Minecraft?" only once they've settled in
TALKING_S = 10 * 60                   # mid-conversation, she just talks; no game comments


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
    return playing[0] if (random.random() if roll is None else roll) < cfg.tuning.glance_chance else None


TALK_OVER_S = 2 * 3600                # this long since they last wrote: the talk has ended
FOLLOW_UP_DAYS = 3                    # ask about a dated thing up to this many days after


def talk_over(person, memory, *, on_call: bool, now: float | None = None) -> bool:
    """Has a talk with them ended that she hasn't written up yet?"""
    now = now or time.time()
    if on_call or not person.last_seen or now - person.last_seen < TALK_OVER_S:
        return False
    mark = int(memory.state(f"wrapped:{person.user_id}") or 0)
    return bool(memory.turns_after(person.user_id, mark))


def follow_up(cfg, person, memory, *, now: float | None = None):
    """A dated thing that's over and she hasn't asked about, if a nudge is allowed now."""
    from . import render
    now = now or time.time()
    row = memory.to_follow_up(person.user_id, render.local_day(person, now),
                              render.local_day(person, now - FOLLOW_UP_DAYS * DAY))
    return row if row and may_nudge(cfg, person, memory, now=now) else None


MUSE_KINDS = {"thought": 0.5, "plan": 0.3, "story": 0.2}
MUSE_ABOUT_S = 14 * DAY               # only people she's talked to lately


def may_muse(cfg, memory, people, *, busy: bool, now: float | None = None,
             roll: float | None = None) -> bool:
    """Time for a thought? Only when nobody's talking to her, on a gap, under a daily cap."""
    now = now or time.time()
    if not cfg.muse_per_day or busy:
        return False
    if any(now - p.last_seen < TALKING_S for p in people):
        return False
    n, last = memory.jotted_since(now - DAY)
    if n >= cfg.muse_per_day or now - last < cfg.muse_every_min * 60:
        return False
    return (random.random() if roll is None else roll) < cfg.tuning.muse_chance


def pick_muse(people, now: float | None = None, rng=random):
    """(person, kind) to think about, favouring whoever she talked to most recently."""
    now = now or time.time()
    near = [p for p in people if p.last_seen and now - p.last_seen < MUSE_ABOUT_S]
    if not near:
        return None
    who = rng.choices(near, [1 / (1 + (now - p.last_seen) / DAY) for p in near])[0]
    return who, rng.choices(list(MUSE_KINDS), list(MUSE_KINDS.values()))[0]


async def idle_loop(bot) -> None:
    await bot.wait_until_ready()
    while not bot.is_closed():
        await asyncio.sleep(bot.cfg.idle_every_s * random.uniform(0.67, 1.33))
        try:
            await look_around(bot)
        except Exception as err:
            logger.warning("idle look failed: %s", err)


async def look_around(bot) -> None:
    cfg, memory, call = bot.cfg, bot.heart.memory, bot.phone.call
    people = [p for p in memory.people() if cfg.allows(p.user_id)]
    for person in people:
        on_call = call is not None and call.user_id == person.user_id
        if talk_over(person, memory, on_call=on_call):
            await bot.heart.wrap_up(person)
            break                                      # one brain call per look
    for person in people:
        due = follow_up(cfg, person, memory)
        if due:
            await maybe_nudge(bot, person.user_id, follow_up=due)
            break
    for person in people if cfg.presence else ():
        game = bot.activity_of(person.user_id)
        if bot.watch.seen(person.user_id, game):
            logger.info("%s is playing %s", person.name, game)
        on_call = call is not None and call.user_id == person.user_id
        if may_glance(cfg, person, memory, bot.watch, on_call=on_call):
            await maybe_nudge(bot, person.user_id, activity=game, minutes=bot.watch.minutes(person.user_id))
    if may_muse(cfg, memory, people, busy=call is not None):
        picked = pick_muse(people)
        if picked:
            person, kind = picked
            playing = bot.watch.since.get(person.user_id)
            await bot.heart.muse(person, kind, playing[0] if playing else None)
