"""python -m kitten [--check]"""
from __future__ import annotations

import asyncio
import logging
import sys

from .config import Config


def main() -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)-14s %(message)s",
                        datefmt="%H:%M:%S")
    cfg = Config.from_env()

    from .dress import Wardrobe
    wardrobe = Wardrobe(cfg.dress_dir, cfg.dress)
    from .voice.sink import VOICE_AVAILABLE, VOICE_IMPORT_ERROR, davey
    from .voice.tts import Voices
    voices = Voices(cfg, wardrobe.latest.voices, wardrobe.latest.sovits)

    rows = [
        ("config", not cfg.problems(), "; ".join(cfg.problems())),
        ("dress", True, f"{wardrobe.name}: versions {sorted(wardrobe.versions)}"),
        ("voice receive", VOICE_AVAILABLE, VOICE_IMPORT_ERROR or "discord-ext-voice-recv"),
        ("DAVE (davey)", davey is not None, "pip install davey  (calls fail without it since Mar 2026)"),
        ("voices", bool(voices.backends), ", ".join(voices.backends) or "none set: text only"),
    ]
    for name, ok, note in rows:
        print(f"  {'ok ' if ok else '-- '} {name:<14} {note}")
    if "--check" in sys.argv:
        return 0 if not cfg.problems() else 1
    if cfg.problems():
        print("\nfix the config above (see .env.example), then run again")
        return 1

    from .bot import Kitten
    from .brain import Brain
    from .heart import Heart
    from .memory import Memory
    from .voice.ear import Ear

    async def run() -> None:
        brain = Brain(cfg.brain_url, cfg.brain_model, cfg.brain_key, cfg.brain_timeout)
        ear = Ear(cfg.ear_url, cfg.ear_model, cfg.ear_key, cfg.ear_language)
        bot = Kitten(cfg, Heart(brain, Memory(cfg.db_path), wardrobe), voices, ear)
        try:
            await bot.start(cfg.token)
        finally:
            await bot.phone.hang_up("shutting down")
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
