"""Pretend-play. A game is a scene added to her prompt (written in render.py), plus a little state."""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, field

from . import render
from .dress import Dress

IDLE_END_S = 30 * 60
RPS = ("rock", "paper", "scissors")
BEATS = {"rock": "scissors", "paper": "rock", "scissors": "paper"}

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
        if self.kind == "twenty":
            self.asked += 1
        return render.scene(self, dress)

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
