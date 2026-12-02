"""python -m kitten [--check [--all-voices]]"""
from __future__ import annotations

import asyncio
import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .config import Config


def setup_logging(log_dir: str) -> Path | None:
    """Console plus logs/kitten.log (5 MB x 5, then the oldest goes). Empty LOG_DIR = console only."""
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    path = None
    if log_dir:
        path = Path(log_dir) / "kitten.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(RotatingFileHandler(path, maxBytes=5_000_000, backupCount=5, encoding="utf-8"))
    fmt = logging.Formatter("%(asctime)s %(name)-14s %(levelname)-7s %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for h in handlers:
        h.setFormatter(fmt)
        root.addHandler(h)
    return path


def main() -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    from .config import apply_config_file
    apply_config_file()                     # CONFIG.toml fills what .env left unset
    setup_logging(os.environ.get("LOG_DIR", "logs"))
    cfg = Config.from_env()

    from .dress import Wardrobe
    wardrobe = Wardrobe(cfg.dress_dir, cfg.dress)
    from .voice.sink import VOICE_AVAILABLE, VOICE_IMPORT_ERROR, davey_problem
    try:
        from importlib.metadata import version as _version
        davey_version = _version("davey")
    except Exception:
        davey_version = None
    dave_issue = davey_problem(davey_version)
    from .voice.tts import Voices
    voices = Voices(cfg, wardrobe.latest.voices, wardrobe.latest.sovits)

    from .voice.ear import model_problem
    ear_issue = model_problem(cfg.ear_url, cfg.ear_model, cfg.ear_key)

    rows = [
        ("config", not cfg.problems(), "; ".join(cfg.problems())),
        ("brain", True, cfg.brain_name()),
        ("dress", True, f"{wardrobe.name}: versions {sorted(wardrobe.versions)}"),
        ("voice receive", VOICE_AVAILABLE, VOICE_IMPORT_ERROR or "discord-ext-voice-recv"),
        ("DAVE (davey)", not dave_issue, dave_issue or f"davey {davey_version}"),
        ("voices", bool(voices.backends), ", ".join(voices.backends) or "none set: text only"),
        ("ears", not ear_issue, ear_issue or f"{cfg.ear_model} at {cfg.ear_url}"),
    ]
    for name, ok, note in rows:
        print(f"  {'ok ' if ok else '-- '} {name:<14} {note}")
    if "--check" in sys.argv:
        from . import render

        async def speak_once():
            try:
                return await voices.smoke(render.VOICE_CHECK_LINE,
                                          every_voice="--all-voices" in sys.argv)
            finally:
                await voices.close()

        for name, ok, note in asyncio.run(speak_once()):
            print(f"  {'ok ' if ok else '-- '} {name:<14} {note}")
        return 0 if not cfg.problems() else 1
    if cfg.problems():
        print("\nfix the config above (see .env.example), then run again")
        return 1

    from .bot import Kitten, start_with_fallback
    from .brain import make_brain
    from .heart import Heart
    from .journal import Journal
    from .memory import Memory
    from .voice.ear import Ear

    async def run() -> None:
        brain = make_brain(cfg)
        ear = Ear(cfg.ear_url, cfg.ear_model, cfg.ear_key, cfg.ear_language)
        memory = Memory(cfg.db_path, Journal(cfg.journal_dir))
        heart = Heart(brain, memory, wardrobe, cfg.tuning)
        bots: list = []
        try:
            await start_with_fallback(lambda: Kitten(cfg, heart, voices, ear), cfg, bots)
        finally:
            if bots:
                await bots[-1].phone.hang_up("shutting down")
            await voices.close()
            await ear.close()
            await brain.close()

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
