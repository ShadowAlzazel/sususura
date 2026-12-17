"""Memory: one small SQLite file. People, what was said, and what she knows about them."""
from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from .journal import Journal

DAY = 86_400.0
NOTE_TTL = 60 * DAY          # Seraphim's "user" layer decays at 60d too
KIND_TTL = {"fact": NOTE_TTL, "episode": 30 * DAY, "saw": 14 * DAY}   # each kind fades on its own clock
KINDS = tuple(KIND_TTL)
SCHEMA = """
CREATE TABLE IF NOT EXISTS people (
    user_id      INTEGER PRIMARY KEY,
    name         TEXT NOT NULL,
    dress        INTEGER,                 -- dress version they're pinned to
    voice        TEXT,                    -- backend: kokoro | sovits | amika | elevenlabs
    voice_id     TEXT,                    -- voice within that backend
    nudges       INTEGER NOT NULL DEFAULT 0,
    calls        INTEGER NOT NULL DEFAULT 0,  -- may she offer calls on her own?
    voice_notes  INTEGER NOT NULL DEFAULT 0,  -- 0 off, 1 sometimes, 2 always (DMs only)
    quiet_from   INTEGER NOT NULL DEFAULT 23, -- local hour
    quiet_to     INTEGER NOT NULL DEFAULT 9,
    tz_offset    INTEGER NOT NULL DEFAULT 0,  -- hours from UTC
    last_seen    REAL NOT NULL DEFAULT 0,
    last_nudge   REAL NOT NULL DEFAULT 0,
    dm_channel   INTEGER
);
CREATE TABLE IF NOT EXISTS turns (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    place    INTEGER NOT NULL,            -- channel id
    user_id  INTEGER NOT NULL,            -- whose conversation (0 = hers)
    role     TEXT NOT NULL,               -- user | assistant
    text     TEXT NOT NULL,
    medium   TEXT NOT NULL DEFAULT 'text',
    at       REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS turns_place ON turns(place, id);
CREATE TABLE IF NOT EXISTS notes (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id  INTEGER NOT NULL,
    text     TEXT NOT NULL,
    at       REAL NOT NULL,
    hits     INTEGER NOT NULL DEFAULT 0,
    kind     TEXT NOT NULL DEFAULT 'fact',  -- fact | episode | saw
    due      TEXT,                          -- episode: their local date it happens (YYYY-MM-DD)
    asked    INTEGER NOT NULL DEFAULT 0     -- she already followed up on it
);
CREATE INDEX IF NOT EXISTS notes_user ON notes(user_id);
CREATE TABLE IF NOT EXISTS nudge_log (user_id INTEGER, at REAL);
CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT NOT NULL);   -- small things about her
CREATE TABLE IF NOT EXISTS journal (           -- what she thought, wrote or planned while idle
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id  INTEGER NOT NULL,            -- who it's about
    kind     TEXT NOT NULL,               -- thought | story | plan
    text     TEXT NOT NULL,
    at       REAL NOT NULL,
    shared   INTEGER NOT NULL DEFAULT 0   -- sent to them in a nudge
);
"""
ON_MIND_S = 2 * DAY          # a thought older than this has passed


@dataclass
class Person:
    user_id: int
    name: str
    dress: int | None
    voice: str | None
    voice_id: str | None
    nudges: bool
    calls: bool
    voice_notes: int
    quiet_from: int
    quiet_to: int
    tz_offset: int
    last_seen: float
    last_nudge: float
    dm_channel: int | None

    def local_hour(self, now: float | None = None) -> int:
        return int(((now or time.time()) / 3600 + self.tz_offset) % 24)

    def quiet(self, now: float | None = None) -> bool:
        h = self.local_hour(now)
        a, b = self.quiet_from, self.quiet_to
        return (a <= h or h < b) if a > b else (a <= h < b)


class Memory:
    def __init__(self, path: Path | str, journal: Journal | None = None):
        self.jsonl = journal or Journal(None)
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self._add_missing_columns()

    def _add_missing_columns(self) -> None:
        """Older kitten.db files predate some columns. Add them; never drop anything."""
        have = {r["name"] for r in self.db.execute("PRAGMA table_info(people)")}
        if "voice_notes" not in have:
            self.db.execute("ALTER TABLE people ADD COLUMN voice_notes INTEGER NOT NULL DEFAULT 0")
        have = {r["name"] for r in self.db.execute("PRAGMA table_info(notes)")}
        for col, decl in (("kind", "TEXT NOT NULL DEFAULT 'fact'"), ("due", "TEXT"),
                          ("asked", "INTEGER NOT NULL DEFAULT 0")):
            if col not in have:
                self.db.execute(f"ALTER TABLE notes ADD COLUMN {col} {decl}")
        self.db.commit()

    # ---------------------------------------------------------------- people

    def person(self, user_id: int, name: str = "", dress: int | None = None) -> Person:
        row = self.db.execute("SELECT * FROM people WHERE user_id=?", (user_id,)).fetchone()
        if row is None:
            self.db.execute("INSERT INTO people(user_id, name, dress) VALUES (?,?,?)",
                            (user_id, name or str(user_id), dress))
            self.db.commit()
            row = self.db.execute("SELECT * FROM people WHERE user_id=?", (user_id,)).fetchone()
        elif name and row["name"] != name:
            self.set(user_id, name=name)
            row = self.db.execute("SELECT * FROM people WHERE user_id=?", (user_id,)).fetchone()
        return Person(**{k: row[k] for k in row.keys()} | {
            "nudges": bool(row["nudges"]), "calls": bool(row["calls"])})

    _SETTABLE = {"name", "dress", "voice", "voice_id", "nudges", "calls", "voice_notes", "quiet_from",
                 "quiet_to", "tz_offset", "last_seen", "last_nudge", "dm_channel"}

    def set(self, user_id: int, **fields) -> None:
        bad = set(fields) - self._SETTABLE
        if bad:
            raise KeyError(f"not settable: {bad}")
        cols = ", ".join(f"{k}=?" for k in fields)
        self.db.execute(f"UPDATE people SET {cols} WHERE user_id=?", (*fields.values(), user_id))
        self.db.commit()

    def people(self) -> list[Person]:
        ids = [r[0] for r in self.db.execute("SELECT user_id FROM people")]
        return [self.person(i) for i in ids]

    def forget(self, user_id: int) -> None:
        """Everything about this person goes. No soft delete."""
        for table in ("turns", "notes", "nudge_log", "journal", "people"):
            self.db.execute(f"DELETE FROM {table} WHERE user_id=?", (user_id,))
        self.db.execute("DELETE FROM state WHERE key=?", (f"wrapped:{user_id}",))
        self.db.commit()
        self.jsonl.forget(user_id)

    def _name(self, user_id: int) -> str:
        row = self.db.execute("SELECT name FROM people WHERE user_id=?", (user_id,)).fetchone()
        return row[0] if row else str(user_id)

    # ----------------------------------------------------------------- turns

    def say(self, place: int, user_id: int, role: str, text: str, medium: str = "text", *,
            kind: str | None = None, **meta) -> None:
        """A turn, into the db and the JSONL journal (with whatever the brain reported)."""
        now = time.time()
        self.db.execute("INSERT INTO turns(place,user_id,role,text,medium,at) VALUES (?,?,?,?,?,?)",
                        (place, user_id, role, text, medium, now))
        self.db.commit()
        self.jsonl.write(role=role, content=text, user=self._name(user_id), user_id=user_id,
                           kind=kind or medium, medium=medium, room=place, now=now, **meta)

    def recent(self, place: int, limit: int = 24) -> list[sqlite3.Row]:
        rows = self.db.execute(
            "SELECT * FROM turns WHERE place=? ORDER BY id DESC LIMIT ?", (place, limit)).fetchall()
        return rows[::-1]

    def turns_after(self, user_id: int, turn_id: int) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT * FROM turns WHERE user_id=? AND id>? ORDER BY id", (user_id, turn_id)).fetchall()

    def turns_since(self, user_id: int, since: float) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT * FROM turns WHERE user_id=? AND at>? ORDER BY id", (user_id, since)).fetchall()

    # ----------------------------------------------------------------- notes

    def note(self, user_id: int, text: str, kind: str = "fact", due: str | None = None,
             at: float | None = None) -> bool:
        """Remember something. The same text again reinforces it instead. True when it's new."""
        text = text.strip(" -•\t")
        if len(text) < 4 or kind not in KIND_TTL:
            return False
        at = at or time.time()
        dup = self.db.execute("SELECT id FROM notes WHERE user_id=? AND kind=? AND lower(text)=lower(?)",
                              (user_id, kind, text)).fetchone()
        if dup:
            self.db.execute("UPDATE notes SET at=?, hits=hits+1 WHERE id=?", (at, dup[0]))
        else:
            self.db.execute("INSERT INTO notes(user_id,text,at,kind,due) VALUES (?,?,?,?,?)",
                            (user_id, text, at, kind, due))
        self.db.commit()
        return not dup

    def _fade(self, user_id: int, now: float) -> None:
        for kind, ttl in KIND_TTL.items():
            self.db.execute("DELETE FROM notes WHERE user_id=? AND kind=? AND at<?", (user_id, kind, now - ttl))

    def notes(self, user_id: int, limit: int = 15) -> list[str]:
        return [text for _, text in self.recall(user_id, limit)]

    def recall(self, user_id: int, limit: int = 15) -> list[tuple[int, str]]:
        """(id, text) of facts, most-reinforced and freshest first; past their TTL they're gone."""
        self._fade(user_id, time.time())
        rows = self.db.execute(
            "SELECT id, text FROM notes WHERE user_id=? AND kind='fact' ORDER BY hits DESC, at DESC LIMIT ?",
            (user_id, limit)).fetchall()
        return [(r[0], r[1]) for r in rows]

    def lately(self, user_id: int, limit: int = 6, now: float | None = None) -> list[sqlite3.Row]:
        """Episodes and things she saw, newest first."""
        self._fade(user_id, now or time.time())
        return self.db.execute(
            "SELECT * FROM notes WHERE user_id=? AND kind IN ('episode','saw') ORDER BY at DESC LIMIT ?",
            (user_id, limit)).fetchall()

    def coming_up(self, user_id: int, today: str, limit: int = 3) -> list[sqlite3.Row]:
        """Dated episodes from today on, soonest first."""
        return self.db.execute(
            "SELECT * FROM notes WHERE user_id=? AND kind='episode' AND due>=? ORDER BY due LIMIT ?",
            (user_id, today, limit)).fetchall()

    def to_follow_up(self, user_id: int, today: str, since: str) -> sqlite3.Row | None:
        """A dated episode that's over (before today, on or after since) she hasn't asked about."""
        return self.db.execute(
            "SELECT * FROM notes WHERE user_id=? AND kind='episode' AND asked=0 AND due<? AND due>=? "
            "ORDER BY due DESC LIMIT 1", (user_id, today, since)).fetchone()

    def followed_up(self, note_id: int) -> None:
        self.db.execute("UPDATE notes SET asked=1 WHERE id=?", (note_id,))
        self.db.commit()

    def remembered(self, user_id: int, limit: int = 40) -> dict[str, list[sqlite3.Row]]:
        """Everything she remembers about them, by kind, for /notes."""
        self._fade(user_id, time.time())
        return {k: self.db.execute("SELECT * FROM notes WHERE user_id=? AND kind=? ORDER BY at DESC LIMIT ?",
                                   (user_id, k, limit)).fetchall() for k in KINDS}

    # ----------------------------------------------------------------- state

    def state(self, key: str) -> str | None:
        row = self.db.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def keep(self, key: str, value: str) -> None:
        self.db.execute("INSERT INTO state(key, value) VALUES (?,?) "
                        "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
        self.db.commit()

    # ---------------------------------------------------------------- nudges

    # --------------------------------------------------------------- journal

    def jot(self, user_id: int, kind: str, text: str, at: float | None = None, **meta) -> None:
        at = at or time.time()
        self.db.execute("INSERT INTO journal(user_id,kind,text,at) VALUES (?,?,?,?)", (user_id, kind, text, at))
        self.db.commit()
        self.jsonl.write(role="assistant", content=text, user=self._name(user_id), user_id=user_id,
                           kind=kind, medium="private", room=None, now=at, **meta)

    def on_mind(self, user_id: int, kinds: tuple[str, ...] = ("thought", "story", "plan"),
                limit: int = 3, now: float | None = None) -> list[sqlite3.Row]:
        """Fresh, unshared entries about this person, newest first."""
        now = now or time.time()
        self.db.execute("DELETE FROM journal WHERE at<?", (now - NOTE_TTL,))
        marks = ",".join("?" * len(kinds))
        return self.db.execute(
            f"SELECT * FROM journal WHERE user_id=? AND shared=0 AND at>? AND kind IN ({marks}) "
            "ORDER BY at DESC LIMIT ?", (user_id, now - ON_MIND_S, *kinds, limit)).fetchall()

    def shared(self, entry_id: int) -> None:
        self.db.execute("UPDATE journal SET shared=1 WHERE id=?", (entry_id,))
        self.db.commit()

    def journal(self, limit: int = 6) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM journal ORDER BY at DESC LIMIT ?", (limit,)).fetchall()

    def jotted_since(self, since: float) -> tuple[int, float]:
        """(how many entries since then, when the latest one was written)."""
        n, last = self.db.execute("SELECT count(*), max(at) FROM journal WHERE at>?", (since,)).fetchone()
        return n, last or 0.0

    def nudged(self, user_id: int) -> None:
        now = time.time()
        self.db.execute("INSERT INTO nudge_log VALUES (?,?)", (user_id, now))
        self.db.execute("UPDATE people SET last_nudge=? WHERE user_id=?", (now, user_id))
        self.db.commit()

    def nudges_today(self, user_id: int) -> int:
        return self.db.execute("SELECT count(*) FROM nudge_log WHERE user_id=? AND at>?",
                               (user_id, time.time() - DAY)).fetchone()[0]
