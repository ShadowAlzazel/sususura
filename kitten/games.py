"""Pretend-play. A game is a scene added to her prompt, plus a little state."""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, field

from .dress import Dress

IDLE_END_S = 30 * 60
RPS = ("rock", "paper", "scissors")
BEATS = {"rock": "scissors", "paper": "rock", "scissors": "paper"}

SECRET_PROMPT = [
    {"role": "system", "content": "Pick one concrete, well-known thing for a game of 20 questions "
                                  "(an animal, food, object or place). Answer with only its name."},
    {"role": "user", "content": "pick"},
]


@dataclass
class Game:
    kind: str                         # pretend | twenty | wyr | rps
    title: str = ""
    secret: str = ""
    asked: int = 0
    score: dict = field(default_factory=lambda: {"you": 0, "me": 0})
    touched: float = field(default_factory=time.time)

    def scene(self, dress: Dress) -> str:
        self.touched = time.time()
        if self.kind == "pretend":
            return dress.pretend_play.format(game=self.title)
        if self.kind == "twenty":
            self.asked += 1
            return (f"You're playing 20 questions. You secretly picked: {self.secret}. "
                    f"This is about question {self.asked} of 20. Answer their yes/no question honestly "
                    "with yes, no, or sort of, plus a tiny playful line. If they guess it, celebrate "
                    "loudly. Never say the answer unless they give up or pass question 20.")
        if self.kind == "wyr":
            return ("You're playing would-you-rather. Answer theirs with a real pick and a silly reason, "
                    "then ask them a new fun one. Keep it wholesome.")
        if self.kind == "rps":
            return (f"You're playing rock-paper-scissors with buttons. Score: them {self.score['you']}, "
                    f"you {self.score['me']}. You're a dramatic sore loser and a smug winner.")
        return ""

    def stale(self) -> bool:
        return time.time() - self.touched > IDLE_END_S


def rps_round(game: Game, theirs: str, rng: random.Random | None = None) -> tuple[str, str]:
    """-> (her throw, 'win' | 'lose' | 'tie' from THEIR side)."""
    mine = (rng or random).choice(RPS)
    if theirs == mine:
        result = "tie"
    elif BEATS[theirs] == mine:
        result = "win"
        game.score["you"] += 1
    else:
        result = "lose"
        game.score["me"] += 1
    game.touched = time.time()
    return mine, result


class Table:
    """Games in progress, one per place (DM, channel, or call)."""

    def __init__(self):
        self._games: dict[int, Game] = {}

    def get(self, place: int) -> Game | None:
        g = self._games.get(place)
        if g and g.stale():
            del self._games[place]
            return None
        return g

    def start(self, place: int, game: Game) -> Game:
        self._games[place] = game
        return game

    def stop(self, place: int) -> Game | None:
        return self._games.pop(place, None)
