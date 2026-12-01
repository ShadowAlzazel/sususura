"""Every prompt, every format and every regex lives here (Seraphim's rule)."""
from __future__ import annotations

import re
import time
from datetime import datetime, timezone

from .dress import Dress
from .memory import Person

TEXT, VOICE = "text", "voice"
DISCORD_LIMIT = 2000

_EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿️‍]")
_BOLD = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")         # **word** is emphasis, keep the word
_ACTION = re.compile(r"\*[^*]{1,80}\*")          # *purrs* is stage direction, drop it
_MARKUP = re.compile(r"[*_`~#>|]")
_CUSTOM_EMOJI = re.compile(r"<a?:\w+:\d+>")
_TEXT_FACE = re.compile(r"(?<!\w)(:3|:D|xD|uwu|owo|>_<|\^_\^|;-?\)|:-?\)|:-?\()(?!\w)", re.I)
SENTENCE_END = re.compile(r"[.!?…。！？~]+['\")\]]?(\s|$)|\n")


def system(dress: Dress, person: Person, notes: list[str], *, place: str, medium: str,
           activity: str | None = None, scene: str | None = None,
           now: float | None = None) -> str:
    now = now or time.time()
    local = datetime.fromtimestamp(now + person.tz_offset * 3600, tz=timezone.utc)
    parts = [
        dress.core,
        dress.voice_style if medium == VOICE else dress.text_style,
        "## Right now",
        f"You're talking with {person.name} "
        + ("in a private DM." if place == "dm" else "in a server channel; others may read along.")
        + (" You're on a voice call with them." if medium == VOICE else ""),
        f"It's {local:%A} around {local:%-I %p} for them.",
    ]
    if activity:
        parts.append(f"Discord shows they're currently playing: {activity}.")
    if notes:
        parts.append("## What you know about " + person.name)
        parts += [f"- {n}" for n in notes]
    if scene:
        parts += ["## Game", scene]
    parts += ["## Boundaries (these win)", dress.boundaries]
    return "\n".join(p for p in parts if p)


def history(rows) -> list[dict]:
    return [{"role": r["role"], "content": r["text"]} for r in rows]


def heard(name: str, text: str, *, server: bool) -> str:
    """How a person's words are stored. Servers have several speakers, so name them."""
    return f"{name}: {text}" if server else text


def extract(dress: Dress, person: Person, known: list[str], convo: str) -> list[dict]:
    return [
        {"role": "system", "content":
            f"You keep {dress.name}'s notes about a friend named {person.name}. "
            "From the conversation, list NEW durable facts about them that would help next time: "
            "name they like, what they play, their pets, plans, likes, dislikes, inside jokes. "
            "Only things they said about themselves. Skip passing moods and anything already known. "
            "Never record passwords, addresses, phone numbers, money details, or anything sexual. "
            "One fact per line, starting with '- '. If nothing is new, answer exactly NONE."},
        {"role": "user", "content":
            "Already known:\n" + ("\n".join(f"- {k}" for k in known) or "(nothing)")
            + "\n\nConversation:\n" + convo},
    ]


def parse_notes(reply: str) -> list[str]:
    if reply.strip().upper().startswith("NONE"):
        return []
    return [ln.strip()[2:].strip() for ln in reply.splitlines()
            if ln.strip().startswith("- ") and len(ln.strip()) > 5][:5]


def nudge(dress: Dress, person: Person, notes: list[str], idea: str,
          activity: str | None = None) -> list[dict]:
    sys = system(dress, person, notes, place="dm", medium=TEXT, activity=activity)
    ask = (f"You're starting a DM out of nowhere because {idea}. "
           "Write just that one opening message, one or two short lines. "
           "Don't say you're an AI being proactive, don't apologize for messaging.")
    if activity:
        ask = (f"You just noticed they started playing {activity}. Send one short excited DM about it "
               "(guess something about how it's going, or ask to be their good-luck charm).")
    return [{"role": "system", "content": sys}, {"role": "user", "content": f"[{ask}]"}]


def texts(reply: str, max_msgs: int = 4) -> list[str]:
    """One reply -> a few Discord messages, the way people actually text."""
    lines = [ln.strip() for ln in reply.strip().splitlines() if ln.strip()]
    if not lines:
        return []
    if len(lines) > max_msgs:
        lines = lines[: max_msgs - 1] + [" ".join(lines[max_msgs - 1:])]
    out = []
    for ln in lines:
        while len(ln) > DISCORD_LIMIT:
            cut = ln.rfind(" ", 0, DISCORD_LIMIT)
            cut = cut if cut > DISCORD_LIMIT // 2 else DISCORD_LIMIT
            out.append(ln[:cut])
            ln = ln[cut:].lstrip()
        out.append(ln)
    return out


def speakable(text: str) -> str:
    """What the TTS should actually say."""
    t = _CUSTOM_EMOJI.sub("", text)
    t = _BOLD.sub(lambda m: m.group(1) or m.group(2), t)
    t = _ACTION.sub("", t)
    t = _EMOJI.sub("", t)
    t = _TEXT_FACE.sub("", t)
    t = _MARKUP.sub("", t)
    t = re.sub(r"https?://\S+", "a link", t)
    t = re.sub(r"\bnya+\b", "nya", t, flags=re.I)
    return re.sub(r"\s+", " ", t).strip()


def typing_delay(text: str) -> float:
    """Seconds she 'types' before a message lands. Feels human, never slow."""
    return min(0.6 + len(text) * 0.025, 3.0)
