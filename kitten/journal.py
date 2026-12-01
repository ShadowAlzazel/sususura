"""An append-only JSONL copy of everything said and thought, so a broken kitten.db loses nothing.

One line per event in <JOURNAL_DIR>/YYYY-MM.jsonl. /forget rewrites the files without that person.
"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger("kitten.journal")
ORIGIN = {"text": "[DISCORD:TEXT]", "note": "[DISCORD:NOTE]", "voice": "[DISCORD:VOICE]",
          "nudge": "[IDLE:NUDGE]", "thought": "[IDLE:THOUGHT]", "plan": "[IDLE:PLAN]", "story": "[IDLE:STORY]"}


class Journal:
    def __init__(self, folder: Path | str | None, session: str | None = None):
        self.folder = Path(folder) if folder else None
        self.session = session or time.strftime("%Y%m%dT%H%M%S", time.gmtime())

    def path(self, now: float | None = None) -> Path | None:
        if not self.folder:
            return None
        return self.folder / f"{time.strftime('%Y-%m', time.gmtime(now or time.time()))}.jsonl"

    def write(self, *, role: str, content: str, user: str, user_id: int, kind: str, room: int | None,
              medium: str | None = None, now: float | None = None, **extra) -> None:
        """One line. A journal that can't be written is logged, never raised: replies come first."""
        path = self.path(now)
        if path is None:
            return
        now = now or time.time()
        line = {"ts": now, "iso": datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds"),
                "session": self.session, "role": role, "content": content, "user": user,
                "user_id": user_id, "origin": ORIGIN.get(kind, f"[{kind.upper()}]"), "surface": "discord",
                "medium": medium or kind, "room": str(room) if room else None,
                **{k: v for k, v in extra.items() if v not in (None, [], {})}}
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(line, ensure_ascii=False) + "\n")
                f.flush()
        except OSError as err:
            logger.warning("journal not written: %s", err)

    def forget(self, user_id: int) -> int:
        """Drop every line about this person from every file. Returns how many went."""
        if not self.folder or not self.folder.is_dir():
            return 0
        gone = 0
        for path in sorted(self.folder.glob("*.jsonl")):
            keep = []
            with open(path, encoding="utf-8") as f:
                for raw in f:
                    try:
                        mine = json.loads(raw).get("user_id") == user_id
                    except ValueError:
                        mine = str(user_id) in raw            # a torn line: drop it if it might be theirs
                    gone += mine
                    if not mine:
                        keep.append(raw)
            tmp = path.with_suffix(".tmp")
            tmp.write_text("".join(keep), encoding="utf-8")
            os.replace(tmp, path)
        return gone

    def lines_today(self, now: float | None = None) -> int:
        path = self.path(now)
        if path is None or not path.is_file():
            return 0
        day = time.strftime("%Y-%m-%d", time.gmtime(now or time.time()))
        with open(path, encoding="utf-8") as f:
            return sum(f'"iso": "{day}' in ln for ln in f)
