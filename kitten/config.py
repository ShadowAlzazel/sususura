"""Everything she reads from the environment, in one place."""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG_FILE = ROOT / "CONFIG.toml"
# These never come from CONFIG.toml: it's committed, they live only in .env.
SECRET_KEYS = {"DISCORD_TOKEN", "ANTHROPIC_KEY", "ANTHROPIC_API_KEY", "BRAIN_KEY", "EAR_KEY",
               "ELEVENLABS_KEY", "OWNER_ID", "ALLOWED_USER_IDS", "HOME_GUILD_ID", "CALL_CATEGORY_ID"}


def config_file_values(path: Path = CONFIG_FILE) -> dict[str, str]:
    """CONFIG.toml flattened to ENV_NAME -> text. Sections are only for reading; keys are env names."""
    if not path.is_file():
        return {}
    out: dict[str, str] = {}

    def walk(table: dict) -> None:
        for key, value in table.items():
            if isinstance(value, dict):
                walk(value)
            elif key.upper() not in SECRET_KEYS:
                out[key.upper()] = str(value).lower() if isinstance(value, bool) else str(value)

    walk(tomllib.loads(path.read_text(encoding="utf-8")))
    return out


def apply_config_file(path: Path = CONFIG_FILE, environ=os.environ) -> list[str]:
    """Fill settings from CONFIG.toml that .env / the environment left unset or blank."""
    filled = []
    for key, value in config_file_values(path).items():
        if not environ.get(key):
            environ[key] = value
            filled.append(key)
    return filled


def _ids(raw: str) -> set[int]:
    return {int(x) for x in raw.replace(" ", "").split(",") if x.strip().isdigit()}


def _bool(raw: str | None, default: bool) -> bool:
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Tuning:
    """How much she reads and writes per turn. CONFIG.toml [tuning]; defaults are the old constants."""
    history_turns: int = 24          # past messages in her prompt (the biggest input-token lever)
    notes_in_prompt: int = 15        # remembered facts about the person in her prompt
    reply_max_tokens: int = 300      # a texted reply
    spoken_max_tokens: int = 120     # a reply she'll say out loud (calls, voice notes)
    opener_max_tokens: int = 120     # a message she sends first
    share_max_tokens: int = 260      # sharing a story/plan she wrote while idle
    muse_max_tokens: int = 220       # an idle thought, story or plan
    notes_max_tokens: int = 200      # the note-taking pass
    temperature: float = 0.9         # ignored by models that take none (Claude Haiku 5.5)
    note_every: int = 8              # their messages between note-taking passes
    lately_in_prompt: int = 6        # recent episodes and things she saw, in her prompt
    wrap_up_after: int = 3           # their messages in a talk before it's worth a diary line
    texts_per_reply: int = 4         # most separate Discord messages one reply is split into
    debounce_s: float = 1.4          # wait this long for "wait" / "u there" before answering
    voice_note_share: float = 0.3    # share of DM replies sent as voice notes on "sometimes"
    glance_chance: float = 0.15      # per idle look: chance she comments on a game
    muse_chance: float = 0.3         # per idle look (after the gap): chance she thinks/writes/plans

    @classmethod
    def from_env(cls) -> "Tuning":
        out = cls()
        for f in fields(cls):
            raw = os.environ.get(f.name.upper(), "")
            if raw.strip():
                setattr(out, f.name, type(getattr(out, f.name))(float(raw)))   # every knob is a number
        return out


@dataclass
class Config:
    # discord
    token: str = ""
    home_guild_id: int = 0                 # where call rooms are made
    call_category_id: int = 0              # optional category for call rooms
    allowed: set[int] = field(default_factory=set)
    owner_id: int = 0
    presence: bool = False                 # see what friends are playing (privileged intents)
    presence_refused: bool = False         # set at launch: presence asked for, but the portal intents are off

    # brain: "openai" = any OpenAI-compatible endpoint (OpenRouter, Ollama, ...); "anthropic" = Claude
    brain: str = "openai"
    anthropic_key: str = ""
    anthropic_model: str = "claude-haiku-5-5"
    brain_url: str = "https://openrouter.ai/api/v1"
    brain_key: str = ""
    brain_model: str = ""
    brain_timeout: float = 60.0
    see_pictures: bool = True              # send pictures from DMs/mentions to the brain

    # ear: any OpenAI-compatible /audio/transcriptions (faster-whisper-server, OpenAI, Groq, ...)
    ear_url: str = "http://127.0.0.1:8000/v1"
    ear_key: str = ""
    ear_model: str = "Systran/faster-whisper-small"
    ear_language: str = "en"

    # mouths: each is on when its url/key is set
    kokoro_url: str = ""                   # Kokoro-FastAPI, e.g. http://127.0.0.1:8880/v1
    sovits_url: str = ""                   # GPT-SoVITS api_v2, e.g. http://127.0.0.1:9880
    amika_url: str = ""                    # OpenAmika voice server, e.g. http://127.0.0.1:8002
    elevenlabs_key: str = ""
    default_voice: str = "kokoro"

    # voice timing (ms), same knobs as Seraphim's sink
    tick_ms: int = 20
    partial_ms: int = 200
    endpoint_ms: int = 450
    min_utterance_ms: int = 300
    barge_in_ms: int = 300                 # real speech needed before she stops talking
    join_grace_ms: int = 1500              # no barge-in this long after the caller joins
    hangup_after_s: int = 60               # empty call room -> she hangs up

    # nudges (turns she starts herself)
    nudge_every_s: int = 600               # how often she considers it
    # idle life (kitten/idle.py)
    idle_every_s: int = 45                 # how often she looks around (jittered 30-60 s)
    muse_every_min: float = 20             # at least this long between thoughts (brain calls)
    muse_per_day: int = 24                 # brain calls a day for thinking; 0 = off
    nudge_min_gap_h: float = 6.0
    nudge_max_per_day: int = 3

    # files
    dress_dir: Path = Path("dress")
    db_path: Path = Path("data/kitten.db")
    journal_dir: Path | None = None        # JSONL copy of every turn and thought; None = off
    speakers_dir: Path = Path(".weights/speakers")  # GPT-SoVITS speaker folders (sovits backend)
    weights_dir: Path = Path(".weights")            # base/ holds the zero-shot weights
    dress: str = ""                        # dress name; empty = the only/first one
    doctor_port: int = 8765                # read-only status page on 127.0.0.1; 0 = off
    tuning: Tuning = field(default_factory=Tuning)

    @classmethod
    def from_env(cls) -> "Config":
        e = os.environ.get
        return cls(
            token=e("DISCORD_TOKEN", ""),
            home_guild_id=int(e("HOME_GUILD_ID", "0") or 0),
            call_category_id=int(e("CALL_CATEGORY_ID", "0") or 0),
            allowed=_ids(e("ALLOWED_USER_IDS", "")),
            owner_id=int(e("OWNER_ID", "0") or 0),
            presence=_bool(e("PRESENCE"), False),
            brain=(e("BRAIN", "") or "openai").strip().lower(),
            anthropic_key=e("ANTHROPIC_API_KEY", "") or e("ANTHROPIC_KEY", ""),
            anthropic_model=e("ANTHROPIC_MODEL", "") or cls.anthropic_model,
            brain_url=e("BRAIN_URL", cls.brain_url).rstrip("/"),
            brain_key=e("BRAIN_KEY", ""),
            brain_model=e("BRAIN_MODEL", ""),
            brain_timeout=float(e("BRAIN_TIMEOUT", "60")),
            see_pictures=_bool(e("SEE_PICTURES"), True),
            ear_url=e("EAR_URL", cls.ear_url).rstrip("/"),
            ear_key=e("EAR_KEY", ""),
            ear_model=e("EAR_MODEL", cls.ear_model),
            ear_language=e("EAR_LANGUAGE", "en"),
            kokoro_url=e("KOKORO_URL", "").rstrip("/"),
            sovits_url=e("SOVITS_URL", "").rstrip("/"),
            amika_url=e("AMIKA_URL", "").rstrip("/"),
            elevenlabs_key=e("ELEVENLABS_KEY", ""),
            default_voice=e("DEFAULT_VOICE", "kokoro"),
            endpoint_ms=int(e("ENDPOINT_MS", "450")),
            partial_ms=int(e("PARTIAL_MS", "200")),
            barge_in_ms=int(e("BARGE_IN_MS", "300")),
            join_grace_ms=int(e("JOIN_GRACE_MS", "1500")),
            hangup_after_s=int(e("HANGUP_AFTER_S", "60")),
            nudge_every_s=int(e("NUDGE_EVERY_S", "600")),
            idle_every_s=int(e("IDLE_EVERY_S", "45")),
            muse_every_min=float(e("MUSE_EVERY_MIN", "20")),
            muse_per_day=int(e("MUSE_PER_DAY", "24")),
            nudge_min_gap_h=float(e("NUDGE_MIN_GAP_H", "6")),
            nudge_max_per_day=int(e("NUDGE_MAX_PER_DAY", "3")),
            dress_dir=Path(e("DRESS_DIR", "dress")),
            db_path=Path(e("DB_PATH", "data/kitten.db")),
            journal_dir=Path(e("JOURNAL_DIR", "data/journal")) if e("JOURNAL_DIR", "data/journal") else None,
            speakers_dir=Path(e("SPEAKERS_DIR", "") or ".weights/speakers"),
            weights_dir=Path(e("WEIGHTS_DIR", "") or ".weights"),
            dress=e("DRESS", ""),
            doctor_port=int(e("DOCTOR_PORT", "8765") or 0),
            tuning=Tuning.from_env(),
        )

    def allows(self, user_id: int) -> bool:
        return user_id == self.owner_id or user_id in self.allowed

    def brain_name(self) -> str:
        return (f"claude: {self.anthropic_model}" if self.brain == "anthropic"
                else f"{self.brain_model or '?'} at {self.brain_url}")

    def problems(self) -> list[str]:
        out = []
        if not self.token:
            out.append("DISCORD_TOKEN is empty")
        if self.brain == "anthropic":
            if not self.anthropic_key:
                out.append("BRAIN=anthropic but ANTHROPIC_API_KEY is empty")
        elif self.brain != "openai":
            out.append(f"BRAIN must be openai or anthropic, not {self.brain!r}")
        elif not self.brain_model:
            out.append("BRAIN_MODEL is empty")
        if not self.allowed and not self.owner_id:
            out.append("nobody is allowed: set OWNER_ID and/or ALLOWED_USER_IDS")
        if not self.home_guild_id:
            out.append("HOME_GUILD_ID is empty: she can't make call rooms or DM anyone outside a shared server")
        return out
