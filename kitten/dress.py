"""Dresses: who she is, versioned, one TOML file per version (Numen's idea)."""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

_FILE = re.compile(r"^(?P<name>[a-z0-9_-]+)\.v(?P<ver>\d+)\.toml$", re.I)


@dataclass(frozen=True)
class Dress:
    name: str
    version: int
    core: str
    text_style: str
    voice_style: str
    boundaries: str
    pretend_play: str
    voices: dict = field(default_factory=dict)
    sovits: dict = field(default_factory=dict)
    nudge_ideas: tuple[str, ...] = ()

    @property
    def tag(self) -> str:
        return f"{self.name.lower()}.v{self.version}"


def load(path: Path) -> Dress:
    d = tomllib.loads(path.read_text(encoding="utf-8"))
    return Dress(
        name=d["name"],
        version=int(d["version"]),
        core=d.get("core", "").strip(),
        text_style=d.get("text_style", "").strip(),
        voice_style=d.get("voice_style", "").strip(),
        boundaries=d.get("boundaries", "").strip(),
        pretend_play=d.get("pretend_play", "").strip(),
        voices=dict(d.get("voices", {})),
        sovits=dict(d.get("sovits", {})),
        nudge_ideas=tuple(d.get("nudges", {}).get("ideas", [])),
    )


class Wardrobe:
    """Every version of one dress. People stay pinned to the version they met."""

    def __init__(self, folder: Path, name: str = ""):
        found: dict[str, dict[int, Path]] = {}
        for p in sorted(folder.glob("*.toml")):
            m = _FILE.match(p.name)
            if m:
                found.setdefault(m["name"].lower(), {})[int(m["ver"])] = p
        if not found:
            raise FileNotFoundError(f"no <name>.v<N>.toml dress in {folder}")
        key = name.lower() or sorted(found)[0]
        if key not in found:
            raise FileNotFoundError(f"no dress named {name!r} in {folder} (have {sorted(found)})")
        self.name = key
        self.versions: dict[int, Dress] = {v: load(p) for v, p in found[key].items()}
        for v, dress in self.versions.items():
            if dress.version != v:
                raise ValueError(f"{key}.v{v}.toml says version = {dress.version}")

    @property
    def latest(self) -> Dress:
        return self.versions[max(self.versions)]

    def get(self, version: int | None) -> Dress:
        return self.versions.get(version or 0) or self.latest
