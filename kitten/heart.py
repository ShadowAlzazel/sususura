"""Who she is when she answers. Knows nothing about Discord: surfaces call this."""
from __future__ import annotations

import asyncio
import logging
import random
import time
from typing import AsyncIterator

from . import render
from .brain import Brain, BrainError
from .config import Tuning
from .dress import Wardrobe
from .games import Table
from .memory import Memory, Person
from .mood import Mood

logger = logging.getLogger("kitten.heart")


class Heart:
    def __init__(self, brain: Brain, memory: Memory, wardrobe: Wardrobe, tuning: Tuning | None = None):
        self.brain = brain
        self.memory = memory
        self.wardrobe = wardrobe
        self.tuning = tuning or Tuning()
        self.games = Table()
        self.mood = Mood(memory)
        self._since_notes: dict[int, int] = {}
        self._noting: set[asyncio.Task] = set()

    def meet(self, user_id: int, name: str) -> Person:
        """A person, pinned to the dress version they first met her in."""
        p = self.memory.person(user_id, name, dress=self.wardrobe.latest.version)
        self.memory.set(user_id, last_seen=time.time())
        return p

    def dress_for(self, person: Person):
        return self.wardrobe.get(person.dress)

    async def reply(self, person: Person, place: int, text: str, *, server: bool = False,
                    medium: str = render.TEXT, activity: str | None = None,
                    pictures: list[tuple[str, bytes]] = (), react: bool = True) -> AsyncIterator[str]:
        """Stream her answer. Records both sides once the answer is whole.
        pictures are (media type, bytes); memory keeps only a mark, never the picture."""
        dress = self.dress_for(person)
        game = self.games.get(place)
        on_mind = [] if server else [(r["kind"], r["text"]) for r in self.memory.on_mind(person.user_id)]
        tune = self.tuning
        recalled = self.memory.recall(person.user_id, tune.notes_in_prompt)
        lately = [] if server else self.memory.lately(person.user_id, tune.lately_in_prompt)
        coming = [] if server else self.memory.coming_up(person.user_id, render.local_day(person))
        sys = render.system(dress, person, [t for _, t in recalled], lately=lately, coming=coming,
                            place="server" if server else "dm", medium=medium, activity=activity,
                            scene=game.scene(dress) if game else None, on_mind=on_mind,
                            mood=self.mood.now(), react=react)
        said = render.heard(person.name, text, server=server)
        pictures = list(pictures)
        kept = f"{said} {render.picture_mark(len(pictures))}".strip() if pictures else said
        messages = [{"role": "system", "content": sys},
                    *render.history(self.memory.recent(place, tune.history_turns)),
                    {"role": "user", "content": render.with_pictures(said, pictures) if pictures else said}]
        self.memory.say(place, person.user_id, "user", kept, medium)
        whole, meta, t0 = "", {}, time.monotonic()
        try:
            limit = tune.spoken_max_tokens if medium in render.SPOKEN else tune.reply_max_tokens
            try:
                async for piece in self.brain.stream(messages, temperature=tune.temperature,
                                                     max_tokens=limit, meta=meta):
                    whole += piece
                    yield piece
            except BrainError as err:
                if not pictures or whole:
                    raise
                # a brain that can't read pictures still gets the words
                logger.warning("brain refused the picture(s), answering without them: %s", err)
                blind = f"{said} {render.picture_mark(len(pictures), seen=False)}".strip()
                messages[-1] = {"role": "user", "content": blind}
                async for piece in self.brain.stream(messages, temperature=tune.temperature,
                                                     max_tokens=limit, meta=meta):
                    whole += piece
                    yield piece
        finally:
            if whole.strip():
                self.memory.say(place, person.user_id, "assistant", whole.strip(), medium,
                                latency_ms=round((time.monotonic() - t0) * 1000, 1),
                                recalled=[i for i, _ in recalled], **meta)
            self._count(person)
            if pictures:
                self._later(self.describe(person, text, pictures))

    async def say_once(self, person: Person, place: int, text: str, **kw) -> str:
        return "".join([p async for p in self.reply(person, place, text, **kw)]).strip()

    async def opener(self, person: Person, activity: str | None = None, minutes: int = 0,
                     meta: dict | None = None, follow_up=None) -> str:
        """A message she sends first. follow_up: a dated episode that's over, to ask about."""
        dress = self.dress_for(person)
        idea = random.choice(dress.nudge_ideas or ("you wanted to say hi",))
        saved = None if activity or follow_up else next(
            iter(self.memory.on_mind(person.user_id, ("story", "plan"), 1)), None)
        if saved:
            idea = render.share_idea(saved["kind"], saved["text"])
        if follow_up:
            idea = render.follow_up_idea(follow_up["text"], follow_up["due"])
        msgs = render.nudge(dress, person, self.memory.notes(person.user_id, self.tuning.notes_in_prompt),
                            idea, activity, minutes, mood=self.mood.now(self.memory.people()))
        text = await self.brain.complete(msgs, max_tokens=self.tuning.share_max_tokens if saved
                                         else self.tuning.opener_max_tokens,
                                         temperature=self.tuning.temperature, meta=meta)
        if saved and text:
            self.memory.shared(saved["id"])
        return render.reaction(text)[1]

    async def muse(self, person: Person, kind: str, activity: str | None = None) -> str | None:
        """Think, write or plan about someone while nobody's talking. Kept, never sent from here."""
        before = [r["text"] for r in self.memory.on_mind(person.user_id, limit=5)]
        msgs = render.muse(self.dress_for(person), person, self.memory.notes(person.user_id),
                           kind, before, activity)
        meta: dict = {}
        text = render.parse_muse(await self.brain.complete(
            msgs, max_tokens=self.tuning.muse_max_tokens, temperature=self.tuning.temperature, meta=meta))
        if text:
            self.memory.jot(person.user_id, kind, text, **meta)
            if kind == "story":
                self.mood.feel("dreamy", "wrote_story")
            logger.info("%s about %s: %s", kind, person.name, text.replace("\n", " / ")[:160])
        return text

    # ---------------------------------------------------------- note-taking

    def _later(self, work) -> None:
        t = asyncio.create_task(work)
        self._noting.add(t)
        t.add_done_callback(self._noting.discard)

    def _count(self, person: Person) -> None:
        n = self._since_notes.get(person.user_id, 0) + 1
        self._since_notes[person.user_id] = n
        if n >= self.tuning.note_every:
            self._since_notes[person.user_id] = 0
            self._later(self.take_notes(person))

    async def describe(self, person: Person, said: str, pictures: list[tuple[str, bytes]]) -> list[str]:
        """Remember what was in the pictures they sent, one line each. The pictures aren't kept."""
        try:
            reply = await self.brain.complete(render.describe(person.name, said, pictures),
                                              temperature=0.2, max_tokens=self.tuning.notes_max_tokens)
        except Exception as err:
            logger.info("couldn't describe %s's picture(s): %s", person.name, err)
            return []
        seen = [s for s in render.parse_seen(reply) if self.memory.note(person.user_id, s, kind="saw")]
        if seen:
            logger.info("saw from %s: %s", person.name, seen)
        return seen

    async def wrap_up(self, person: Person) -> str | None:
        """A conversation with them has ended: keep a line about it, and any notes still pending."""
        mark = int(self.memory.state(f"wrapped:{person.user_id}") or 0)
        rows = self.memory.turns_after(person.user_id, mark)
        if not rows:
            return None
        self.memory.keep(f"wrapped:{person.user_id}", str(rows[-1]["id"]))
        if self._since_notes.pop(person.user_id, 0):
            await self.take_notes(person, since=rows[0]["at"] - 1)
        if sum(r["role"] == "user" for r in rows) < self.tuning.wrap_up_after:
            return None
        convo = render.transcript(rows[-60:])
        try:
            reply = await self.brain.complete(render.summarize(self.dress_for(person), person, convo),
                                              temperature=0.2, max_tokens=self.tuning.notes_max_tokens)
        except Exception as err:
            logger.warning("couldn't sum up the talk with %s: %s", person.name, err)
            return None
        line = render.parse_summary(reply)
        if line:
            self.memory.note(person.user_id, line, kind="episode", at=rows[-1]["at"])
            logger.info("talk with %s: %s", person.name, line)
        return line

    async def take_notes(self, person: Person, window_s: float = 6 * 3600,
                         since: float | None = None) -> list[str]:
        rows = self.memory.turns_since(person.user_id, since or time.time() - window_s)[-40:]
        if not rows:
            return []
        convo = render.transcript(rows)
        dress = self.dress_for(person)
        try:
            reply = await self.brain.complete(
                render.extract(dress, person, self.memory.notes(person.user_id, 40), convo),
                temperature=0.2, max_tokens=self.tuning.notes_max_tokens)
        except Exception as err:
            logger.warning("note-taking failed for %s: %s", person.name, err)
            return []
        new = [text for text, due in render.parse_notes(reply)
               if self.memory.note(person.user_id, text, kind="episode" if due else "fact", due=due)]
        if new:
            logger.info("noted about %s: %s", person.name, new)
        return new
