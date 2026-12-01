"""python -m kitten.start [--paths] [--no-bot]: bring up everything she needs, then run her.

Start_Susu.bat calls this. Local paths live in .env (gitignored): asked for once, saved, and
shown again with --paths, so nobody has to dig for them.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

ROOT = Path(__file__).resolve().parents[1]

# key -> (what it is, default relative to ROOT or "", asked for when missing?)
PATHS = {
    "VOICE_ENGINE_DIR": ("GPT-SoVITS voice server folder (has main.py and .venv)", "", True),
    "SPEAKERS_DIR": ("voice folders the server loads", ".weights/speakers", False),
    "WEIGHTS_DIR": ("GPT-SoVITS base and trained weights", ".weights", False),
    "VOICES_DIR": ("private voice data for training", ".voices", False),
    "LOG_DIR": ("logs (kitten.log, voice-server.log)", "logs", False),
}


def resolve_paths(env: dict[str, str], root: Path = ROOT) -> dict[str, Path | None]:
    """Every local path she uses: the saved value, else the default, else None."""
    out: dict[str, Path | None] = {}
    for key, (_, default, _) in PATHS.items():
        raw = (env.get(key) or "").strip() or default
        if not raw:
            out[key] = None
            continue
        p = Path(raw).expanduser()
        out[key] = p if p.is_absolute() else root / p
    return out


def voice_server_cmd(engine: Path, speakers: Path, port: int, character: str = "") -> list[str]:
    cmd = [str(engine / ".venv" / "Scripts" / "python.exe"), "main.py", "--port", str(port),
           "--host", "127.0.0.1", "--speakers-dir", str(speakers)]
    if character:
        cmd += ["--character", character]
    return cmd


def save_path(key: str, value: Path) -> None:
    from dotenv import set_key
    set_key(str(ROOT / ".env"), key, str(value), quote_mode="never")
    os.environ[key] = str(value)


def show_paths(paths: dict[str, Path | None]) -> None:
    print("Local paths (saved in .env; change them there):")
    print(f"  {'REPO':<17} {ROOT}")
    for key, p in paths.items():
        state = "missing" if p is None or not p.exists() else "ok"
        print(f"  {key:<17} {p or '(not set)'}  [{state}]  {PATHS[key][0]}")


def _ok(url: str) -> bool:
    try:
        return httpx.get(url, timeout=3).status_code == 200
    except httpx.HTTPError:
        return False


def _ask_engine_dir() -> Path | None:
    print("\nWhere is the GPT-SoVITS voice server? (the folder with main.py and .venv,")
    print(r"e.g. K:\code_stuff\OpenAmika\OpenAmika\vendor\tts-engine). Blank = skip voices.")
    try:
        raw = input("> ").strip().strip('"')
    except EOFError:
        return None
    if not raw:
        return None
    p = Path(raw).expanduser()
    if not (p / "main.py").is_file():
        print(f"no main.py in {p}; skipping the voice server this time")
        return None
    save_path("VOICE_ENGINE_DIR", p)
    print(f"saved VOICE_ENGINE_DIR={p} to .env")
    return p


def start_docker() -> None:
    if not shutil.which("docker"):
        print("  --  docker not found: Kokoro and whisper won't start")
        return
    r = subprocess.run(["docker", "compose", "up", "-d"], cwd=ROOT, capture_output=True, text=True)
    print("  ok  docker compose up" if r.returncode == 0 else
          f"  --  docker compose failed (is Docker Desktop running?): {r.stderr.strip()[-200:]}")


def ensure_whisper(ear_url: str, model: str) -> None:
    """speaches doesn't fetch its model by itself; ask it to once."""
    base = ear_url.rstrip("/")
    for _ in range(30):
        if _ok(f"{base}/models"):
            break
        time.sleep(1)
    else:
        print(f"  --  whisper not answering at {base}")
        return
    try:
        have = {m.get("id") for m in httpx.get(f"{base}/models", timeout=5).json().get("data", [])}
        if model in have:
            print(f"  ok  whisper model {model}")
            return
        print(f"  ..  downloading whisper model {model} (once)")
        httpx.post(f"{base}/models/{model}", timeout=900).raise_for_status()
        print(f"  ok  whisper model {model}")
    except (httpx.HTTPError, ValueError) as err:
        print(f"  --  whisper model: {err}")


def start_voice_server(paths: dict[str, Path | None], amika_url: str, ask: bool) -> None:
    if not amika_url:
        return
    port = urlparse(amika_url).port or 8002
    ping = amika_url.rstrip("/") + "/ping"
    if _ok(ping):
        print(f"  ok  voice server already up on :{port}")
        return
    engine = paths["VOICE_ENGINE_DIR"]
    if engine is None or not (engine / "main.py").is_file():
        engine = _ask_engine_dir() if ask else None
        if engine is None:
            print("  --  voice server skipped (set VOICE_ENGINE_DIR in .env)")
            return
    speakers = paths["SPEAKERS_DIR"]
    log_dir = paths["LOG_DIR"] or ROOT / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    cmd = voice_server_cmd(engine, speakers, port, os.environ.get("VOICE_CHARACTER", ""))
    log = open(log_dir / "voice-server.log", "w", encoding="utf-8")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(cmd, cwd=engine, stdout=log, stderr=subprocess.STDOUT, creationflags=flags,
                     env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    print(f"  ..  voice server starting on :{port} (log: {log_dir / 'voice-server.log'})")
    for _ in range(240):
        if _ok(ping):
            print("  ok  voice server ready")
            return
        time.sleep(1)
    print("  --  voice server not ready after 4 min; see voice-server.log")


def main() -> int:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    paths = resolve_paths(dict(os.environ))
    if "--paths" in sys.argv:
        show_paths(paths)
        return 0
    os.chdir(ROOT)
    print("Starting Susu's services")
    start_docker()
    ensure_whisper(os.environ.get("EAR_URL", ""), os.environ.get("EAR_MODEL", ""))
    start_voice_server(paths, os.environ.get("AMIKA_URL", ""), ask=sys.stdin.isatty())
    if "--no-bot" in sys.argv:
        return 0
    print()
    return subprocess.call([sys.executable, "-m", "kitten"], cwd=ROOT)


if __name__ == "__main__":
    sys.exit(main())
