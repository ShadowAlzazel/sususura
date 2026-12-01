"""Speaker folders for GPT-SoVITS: <speakers>/<id>/character.json + references/emotions.json."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

# character.json "language" -> GPT-SoVITS api_v2 language code
LANGS = {"english": "en", "chinese": "zh", "mandarin": "zh", "japanese": "ja", "korean": "ko",
         "cantonese": "yue", "en": "en", "zh": "zh", "ja": "ja", "ko": "ko", "yue": "yue"}
BASE_GPT = ("s1v3.ckpt", "s1bert25hz-5kh-longer-epoch=12-step=369668.ckpt")
BASE_SOVITS = ("s2Gv2ProPlus.pth", "s2Gv2Pro.pth", "s2G488k.pth")


class SpeakerError(ValueError):
    pass


@dataclass(frozen=True)
class Speaker:
    id: str
    ref_audio: Path
    prompt_text: str
    prompt_lang: str
    gpt_weights: Path | None          # None = keep whatever the server has
    sovits_weights: Path | None


def ids(speakers_dir: Path | None) -> list[str]:
    if not speakers_dir or not speakers_dir.is_dir():
        return []
    return sorted(p.name for p in speakers_dir.iterdir() if (p / "character.json").is_file())


def _base(base_dir: Path | None, names: tuple[str, ...]) -> Path | None:
    for name in names:
        if base_dir and (base_dir / name).is_file():
            return base_dir / name
    return None


def _weights(folder: Path, name: str, base: Path | None) -> Path | None:
    """A speaker's own .ckpt/.pth if it has one, else the base weights (zero-shot)."""
    if name:
        p = Path(name)
        p = p if p.is_absolute() else folder / p
        if p.is_file():
            return p.resolve()
    return base.resolve() if base else None


def load(speakers_dir: Path, voice_id: str, base_dir: Path | None = None,
         emotion: str = "neutral1") -> Speaker:
    folder = speakers_dir / voice_id
    try:
        char = json.loads((folder / "character.json").read_text(encoding="utf-8"))
        refs = json.loads((folder / "references" / "emotions.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        have = ", ".join(ids(speakers_dir)) or "none"
        raise SpeakerError(f"no speaker {voice_id!r} in {speakers_dir} (have: {have})") from None
    entries = {k: v for k, v in refs.items() if not k.startswith("_") and isinstance(v, dict)}
    entry = entries.get(emotion) or entries.get("neutral1") or next(iter(entries.values()), None)
    if not entry or not entry.get("audio"):
        raise SpeakerError(f"{voice_id}: references/emotions.json has no clips")
    lang = LANGS.get(str(char.get("language", "en")).strip().lower(), "en")
    return Speaker(
        id=voice_id,
        ref_audio=(folder / "references" / entry["audio"]).resolve(),
        prompt_text=str(entry.get("text", "")),
        prompt_lang=lang,
        gpt_weights=_weights(folder, char.get("llm_model", ""), _base(base_dir, BASE_GPT)),
        sovits_weights=_weights(folder, char.get("vocoder_model", ""), _base(base_dir, BASE_SOVITS)),
    )
