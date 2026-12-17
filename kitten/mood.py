"""Her mood. One for the day, picked in the morning, nudged for a few hours by what happens
(a rock-paper-scissors loss, a story she wrote, a day nobody talked to her). No brain call.
How a mood and its reason sound is in render.py (MOOD_FEEL, MOOD_WHY)."""
from __future__ import annotations

import random
import time

DAY_MOODS = {"cozy": 0.35, "hyper": 0.25, "sleepy": 0.2, "dreamy": 0.2}
EVENT_S = 3 * 3600                    # what happened colours her this long, then the day's mood is back
LONELY_AFTER_S = 24 * 3600            # nobody talked to her this long


class Mood:
    def __init__(self, memory, rng: random.Random | None = None):
        self.memory = memory
        self.rng = rng or random.Random()

    def today(self, now: float | None = None) -> str:
        """The day's mood, picked once per local day and kept across restarts."""
        now = now or time.time()
        day = time.strftime("%Y-%m-%d", time.localtime(now))
        kept = self.memory.state("mood_day")
        if kept and kept.startswith(day + " "):
            return kept.split(" ", 1)[1]
        mood = self.rng.choices(list(DAY_MOODS), list(DAY_MOODS.values()))[0]
        self.memory.keep("mood_day", f"{day} {mood}")
        return mood

    def feel(self, mood: str, why: str, now: float | None = None) -> None:
        """Something happened (why is a render.MOOD_WHY key). It wins over the day's mood for a few hours."""
        self.memory.keep("mood_event", f"{(now or time.time()):.0f} {mood} {why}")

    def now(self, people=(), now: float | None = None) -> tuple[str, str]:
        """(mood, why). why is "" for the day's own mood."""
        now = now or time.time()
        event = self.memory.state("mood_event")
        if event:
            at, mood, why = event.split(" ", 2)
            if now - float(at) < EVENT_S:
                return mood, why
        seen = max((p.last_seen for p in people), default=0)
        if seen and now - seen > LONELY_AFTER_S:
            return "lonely", "alone"
        return self.today(now), ""

    def after_rps(self, result: str, now: float | None = None) -> None:
        """result is from THEIR side, as games.rps_round gives it."""
        if result == "win":
            self.feel("sulky", "lost_rps", now)
        elif result == "lose":
            self.feel("smug", "won_rps", now)
