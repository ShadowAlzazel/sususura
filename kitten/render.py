"""Every prompt, every format and every regex lives here (Seraphim's rule)."""
from __future__ import annotations

import base64
import re
import time
from datetime import datetime, timezone

from typing import TYPE_CHECKING

from .dress import Dress
from .memory import Person

if TYPE_CHECKING:
    from .games import Game

TEXT, VOICE, NOTE = "text", "voice", "note"     # NOTE = a voice message in DMs
SPOKEN = (VOICE, NOTE)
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
           on_mind: list[tuple[str, str]] = (), mood: tuple[str, str] | None = None,
           react: bool = True, lately=(), coming=(), now: float | None = None) -> str:
    """lately: memory rows (episodes, things she saw); coming: dated episodes still ahead."""
    now = now or time.time()
    local = local_time(person, now)
    parts = [
        dress.core,
        dress.voice_style if medium == VOICE else dress.text_style,     # a dress's voice_style is about calls
        "## Right now",
        f"You're talking with {person.name} "
        + ("in a private DM." if place == "dm" else "in a server channel; others may read along.")
        + (" You're on a voice call with them." if medium == VOICE else "")
        + (" You're answering with a short voice message they'll play later: one or two "
           "spoken sentences, nothing that only works as text." if medium == NOTE else ""),
        f"It's {local:%A} around {local.hour % 12 or 12} {local:%p} for them.",
    ]
    if medium == TEXT and react:        # a message she starts has nothing to react to
        parts.append(REACT_HOW)
    if activity:
        parts.append(f"Discord shows they're currently playing: {activity}.")
    if notes:
        parts.append("## What you know about " + person.name)
        parts += [f"- {n}" for n in notes]
    if lately:
        parts.append("## Lately with " + person.name)
        parts += [f"- ({ago(r['at'], now)}) {LATELY_LABEL[r['kind']]}{r['text']}" for r in lately]
    if coming:
        parts.append("## Coming up for " + person.name)
        parts += [f"- {day_label(r['due'])}: {r['text']}" for r in coming]
    if on_mind:
        parts.append("## On your mind (from while they were away; bring one up only if it fits "
                     "and you haven't already)")
        parts += [f"- ({ON_MIND_LABEL[k]}) {t}" for k, t in on_mind]
    if mood:
        parts += ["## Your mood", mood_line(*mood)]
    if scene:
        parts += ["## Game", scene]
    parts += ["## Boundaries (these win)", dress.boundaries]
    return "\n".join(p for p in parts if p)


MOOD_FEEL = {
    "cozy": "cozy and content, soft and warm",
    "hyper": "hyper and bouncy, a little extra",
    "sleepy": "sleepy, slow and yawny",
    "dreamy": "dreamy and a bit poetic",
    "sulky": "sulky and pouty (dramatic, not mean)",
    "smug": "smug and gloating (playful)",
    "lonely": "a little lonely and extra happy for company",
}
MOOD_WHY = {
    "lost_rps": "you just lost at rock-paper-scissors",
    "won_rps": "you just won at rock-paper-scissors",
    "wrote_story": "you just wrote a little story",
    "alone": "nobody has talked to you all day",
}


def mood_line(mood: str, why: str = "") -> str:
    """Her mood for the prompt. Colours how she talks; she doesn't announce it."""
    because = f" because {MOOD_WHY[why]}" if why in MOOD_WHY else " today"
    return (f"You're feeling {MOOD_FEEL.get(mood, mood)}{because}. Let it colour how you talk, "
            "lightly. Don't announce it unless they ask how you are.")


# --------------------------------------------------------------- reactions

REACT_HOW = ("You can react to their last message with one emoji, like people do on Discord: start "
             "your reply with [react: 😂] (any emoji). After it write your reply, or nothing if the "
             "reaction says it all. Do it sometimes, not every time.")
_REACT = re.compile(r"^\s*\[react:\s*([^\]\s]{1,40})\s*\]\s*", re.I)


def reaction(reply: str) -> tuple[str | None, str]:
    """[react: 😂] at the start of her reply -> (the emoji, the rest of the reply)."""
    m = _REACT.match(reply or "")
    if not m:
        return None, reply
    return m[1], reply[m.end():].strip()


# ---------------------------------------------------------------- pictures

PICTURE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}   # what Claude can read
MAX_PICTURES = 4                 # per answer; more are only marked
PICTURE_SIDE = 1568              # longest side worth sending (Claude scales bigger ones down anyway)
PICTURE_BYTES = 5 * 1024 * 1024  # Claude's per-image limit
_MAGIC = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"),
          (b"GIF87a", "image/gif"), (b"GIF89a", "image/gif"))


def pictures_word(n: int) -> str:
    return "a picture" if n == 1 else f"{n} pictures"


def picture_mark(n: int, seen: bool = True) -> str:
    """What memory keeps instead of the picture itself."""
    return f"[sent {pictures_word(n)}]" if seen else f"[sent {pictures_word(n)} you can't see]"


def picture_type(data: bytes) -> str | None:
    """The real type, from the bytes: a resized picture may not be what Discord said it was."""
    for magic, kind in _MAGIC:
        if data.startswith(magic):
            return kind
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def picture_url(proxy_url: str, width: int | None, height: int | None,
                side: int = PICTURE_SIDE) -> str | None:
    """Discord's media proxy, asked for a smaller copy. None when the original is small enough."""
    if not proxy_url or not width or not height or max(width, height) <= side:
        return None
    scale = side / max(width, height)
    sep = "&" if "?" in proxy_url else "?"
    return f"{proxy_url}{sep}width={max(1, round(width * scale))}&height={max(1, round(height * scale))}"


def with_pictures(text: str, pictures: list[tuple[str, bytes]]) -> list[dict]:
    """A user turn with pictures, in the OpenAI shape (brain.for_claude converts it)."""
    parts: list[dict] = [{"type": "text", "text": text or picture_mark(len(pictures))}]
    for kind, data in pictures:
        url = f"data:{kind};base64,{base64.b64encode(data).decode()}"
        parts.append({"type": "image_url", "image_url": {"url": url}})
    return parts


_DATA_URL = re.compile(r"data:([\w/+.-]+);base64,(.*)", re.S)


def claude_part(part: dict) -> dict:
    """One OpenAI content part -> the Messages API's shape."""
    if part.get("type") == "image_url":
        m = _DATA_URL.match(part["image_url"]["url"])
        if m:
            return {"type": "image", "source": {"type": "base64", "media_type": m[1], "data": m[2]}}
    return {"type": "text", "text": part.get("text", "")}


def history(rows) -> list[dict]:
    return [{"role": r["role"], "content": r["text"]} for r in rows]


def heard(name: str, text: str, *, server: bool) -> str:
    """How a person's words are stored. Servers have several speakers, so name them."""
    return f"{name}: {text}" if server else text


NEVER_RECORD = "Never record passwords, addresses, phone numbers, money details, or anything sexual."


def extract(dress: Dress, person: Person, known: list[str], convo: str,
            now: float | None = None) -> list[dict]:
    today = local_time(person, now)
    return [
        {"role": "system", "content":
            f"You keep {dress.name}'s notes about a friend named {person.name}. "
            "From the conversation, list NEW durable facts about them that would help next time: "
            "name they like, what they play, their pets, plans, likes, dislikes, inside jokes. "
            "Only things they said about themselves. Skip passing moods and anything already known. "
            f"{NEVER_RECORD} "
            "One fact per line, starting with '- '. "
            "If they mention something coming up on a day you can tell (an exam on friday, a trip "
            "next week), write it as '- [YYYY-MM-DD] what it is', with the date it happens. "
            f"For {person.name} it's {today:%A %Y-%m-%d} now. "
            "If nothing is new, answer exactly NONE."},
        {"role": "user", "content":
            "Already known:\n" + ("\n".join(f"- {k}" for k in known) or "(nothing)")
            + "\n\nConversation:\n" + convo},
    ]


_DATED = re.compile(r"^\[(\d{4}-\d{2}-\d{2})\]\s*(.+)$")


def parse_notes(reply: str) -> list[tuple[str, str | None]]:
    """-> (text, due date or None). A dated line is an episode; the rest are facts."""
    if reply.strip().upper().startswith("NONE"):
        return []
    out = []
    for ln in reply.splitlines():
        ln = ln.strip()
        if not ln.startswith("- ") or len(ln) <= 5:
            continue
        m = _DATED.match(ln[2:].strip())
        out.append((m[2].strip(), m[1]) if m else (ln[2:].strip(), None))
    return out[:5]


def transcript(rows) -> str:
    """Stored turns as plain lines for note-taking and summing up."""
    return "\n".join(f"{'them' if r['role'] == 'user' else 'her'}: {r['text']}" for r in rows)


def summarize(dress: Dress, person: Person, convo: str) -> list[dict]:
    """One conversation that just ended -> a line or two she keeps as an episode."""
    return [
        {"role": "system", "content":
            f"You keep {dress.name}'s diary of talks with a friend named {person.name}. "
            "In one or two short lines, write what this conversation was about and anything that "
            "happened in it (a game you played, news they shared, a joke), so you could bring it "
            "back next week. Past tense, plain words, no quotes. "
            f"{NEVER_RECORD} If it was only greetings, answer exactly NONE."},
        {"role": "user", "content": convo},
    ]


def parse_summary(reply: str, limit: int = 300) -> str | None:
    text = " ".join(ln.strip(" -") for ln in reply.strip().splitlines() if ln.strip())
    if not text or text.upper().startswith("NONE"):
        return None
    return text[:limit]


def describe(name: str, said: str, pictures: list[tuple[str, bytes]]) -> list[dict]:
    """The pictures someone sent -> one line each, so she remembers what she saw."""
    ask = (f"{name} sent you {pictures_word(len(pictures))} with this message: {said or '(no text)'}\n"
           "For each picture write one short line saying what's in it, as a note to remember it by "
           "(a game and what's happening in it, a pet, food, a meme and its joke). One line per "
           f"picture, starting with '- '. {NEVER_RECORD} Never copy out text that looks private.")
    return [{"role": "user", "content": with_pictures(ask, pictures)}]


def parse_seen(reply: str, limit: int = 200) -> list[str]:
    return [ln.strip()[2:].strip()[:limit] for ln in reply.splitlines()
            if ln.strip().startswith("- ") and len(ln.strip()) > 5][:MAX_PICTURES]


LATELY_LABEL = {"episode": "", "saw": "they showed you: "}


def local_time(person: Person, now: float | None = None) -> datetime:
    return datetime.fromtimestamp((now or time.time()) + person.tz_offset * 3600, tz=timezone.utc)


def local_day(person: Person, now: float | None = None) -> str:
    return f"{local_time(person, now):%Y-%m-%d}"


def ago(at: float, now: float | None = None) -> str:
    days = int(((now or time.time()) - at) // 86_400)
    return "today" if days < 1 else "yesterday" if days == 1 else f"{days} days ago"


def day_label(due: str) -> str:
    try:
        return f"{datetime.strptime(due, '%Y-%m-%d'):%a %d %b}"
    except ValueError:
        return due


def follow_up_idea(text: str, due: str) -> str:
    return f"{text} was on {day_label(due)} and you want to know how it went"


NOTES_KIND = {"fact": "what i know", "episode": "what happened", "saw": "what you showed me"}


def notes_page(remembered: dict, limit: int = 1900) -> str:
    """/notes: everything she remembers about them, by kind."""
    parts = []
    for kind, rows in remembered.items():
        if rows:
            parts.append(f"**{NOTES_KIND[kind]}**")
            parts += [f"• {(day_label(r['due']) + ': ') if r['due'] else ''}{r['text']}" for r in rows]
    return "\n".join(parts)[:limit] or "nothing yet! tell me stuff :3"


ON_MIND_LABEL = {"thought": "a thought you had", "story": "a tiny story you wrote for them",
                 "plan": "something you meant to bring up"}
MUSE_ASK = {
    "thought": "Write one private thought about {name}, a line or two, like a diary entry in your "
               "own voice. It's for you, not them.",
    "story": "Write a tiny story or poem for {name}, at most five short lines, about something they "
             "like or did. You might share it with them later.",
    "plan": "Decide one thing to bring up or suggest next time you talk to {name}: a question about "
            "something they told you, a game to play, a callback. One line, starting with a verb.",
}


def muse(dress: Dress, person: Person, notes: list[str], kind: str, before: list[str],
         activity: str | None = None) -> list[dict]:
    """Her alone with her thoughts about one person. Nothing here is sent to them."""
    parts = [dress.core, "## Right now",
             f"Nobody is talking to you. You're alone with your thoughts, thinking about {person.name}."]
    if activity:
        parts.append(f"Discord shows they're playing {activity}.")
    if notes:
        parts += ["## What you know about " + person.name, *[f"- {n}" for n in notes]]
    if before:
        parts += ["## What you already wrote (don't repeat it)", *[f"- {b}" for b in before]]
    parts += ["## Boundaries (these win)", dress.boundaries]
    ask = MUSE_ASK[kind].format(name=person.name) + " No stage directions. If nothing comes, write NONE."
    return [{"role": "system", "content": "\n".join(p for p in parts if p)},
            {"role": "user", "content": f"[{ask}]"}]


def parse_muse(reply: str, limit: int = 600) -> str | None:
    text = _ACTION.sub("", reply).strip().strip('"').strip()
    if not text or text.upper().startswith("NONE"):
        return None
    return text[:limit]


def share_idea(kind: str, text: str) -> str:
    """A journal entry turned into a reason to DM them first."""
    if kind == "story":
        return f"you wrote them a tiny story while they were away and want to share it. Here it is:\n{text}"
    return f"you'd been meaning to: {text}"


def played_for(minutes: int) -> str:
    return f"{minutes} minutes" if minutes < 90 else f"about {minutes / 60:.0f} hours"


def nudge(dress: Dress, person: Person, notes: list[str], idea: str,
          activity: str | None = None, minutes: int = 0,
          mood: tuple[str, str] | None = None) -> list[dict]:
    sys = system(dress, person, notes, place="dm", medium=TEXT, activity=activity, mood=mood, react=False)
    ask = (f"You're starting a DM out of nowhere because {idea}. "
           "Write just that one opening message, one or two short lines (plus the story, if "
           "you're sharing one). "
           "Don't say you're an AI being proactive, don't apologize for messaging.")
    if activity and minutes:
        ask = (f"You've been peeking at their Discord status: they've been playing {activity} for "
               f"{played_for(minutes)}. Send one short DM about it, like you'd love to watch them play "
               "more, or tease them about how long they've been at it. Don't sound like you're tracking them.")
    elif activity:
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
    t = _CUSTOM_EMOJI.sub("", reaction(text)[1])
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


# ------------------------------------------------------------------ games

TWENTY_SECRET = [
    {"role": "system", "content": "Pick one concrete, well-known thing for a game of 20 questions "
                                  "(an animal, food, object or place). Answer with only its name."},
    {"role": "user", "content": "pick"},
]


def scene(game: Game, dress: Dress) -> str:
    """The '## Game' part of her prompt while a game is on."""
    if game.kind == "pretend":
        return dress.pretend_play.format(game=game.title)
    if game.kind == "twenty":
        return (f"You're playing 20 questions. You secretly picked: {game.secret}. "
                f"This is about question {game.asked} of 20. Answer their yes/no question honestly "
                "with yes, no, or sort of, plus a tiny playful line. If they guess it, celebrate "
                "loudly. Never say the answer unless they give up or pass question 20.")
    if game.kind == "wyr":
        return ("You're playing would-you-rather. Answer theirs with a real pick and a silly reason, "
                "then ask them a new fun one. Keep it wholesome.")
    if game.kind == "rps":
        return (f"You're playing rock-paper-scissors with buttons. Score: them {game.score['you']}, "
                f"you {game.score['me']}. You're a dramatic sore loser and a smug winner.")
    return ""


def play_opener(kind: str, title: str = "") -> str:
    """What /play hands her as the first turn of a game."""
    if kind == "twenty":
        return "[Start 20 questions: tell them you've picked something and they can ask yes/no questions.]"
    if kind == "wyr":
        return "[Start would-you-rather with a fun first question.]"
    return f"[You both just started playing {title}. Kick it off in character.]"


def rps_throw(theirs: str, mine: str, result: str) -> str:
    """One rock-paper-scissors round, from their side, for her to react to."""
    return f"[rock-paper-scissors: I threw {theirs}, you threw {mine}, so I {result}. React to it.]"


# ------------------------------------------------------------------- brain

# The Messages API wants a user turn first. A DM she opened herself starts with hers.
VOICE_CHECK_LINE = "hi, it's me, checking my voice."   # --check speaks this on every engine
CONVO_OPENS = "[they opened the chat]"


# ------------------------------------------------------------------- calls

JOINED_CALL = "[they just joined the call]"
