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
    "VOICE_ENGINE_DIR": ("OpenAmika voice server folder (has main.py and .venv)", "", True),
    "SOVITS_ENGINE_DIR": ("upstream GPT-SoVITS (api_v2.py), from python -m kitten.setup_sovits", ".weights/engine", False),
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


def venv_python(engine: Path) -> Path:
    """The engine's own venv python (Windows layout first)."""
    win = engine / ".venv" / "Scripts" / "python.exe"
    return win if win.is_file() or os.name == "nt" else engine / ".venv" / "bin" / "python"


def sovits_server_cmd(engine: Path, port: int) -> list[str]:
    """api_v2.py through our launcher (torchaudio fix), run from the engine folder."""
    return [str(venv_python(engine)), str(ROOT / "kitten" / "voice" / "sovits_launch.py"),
            "-a", "127.0.0.1", "-p", str(port), "-c", "GPT_SoVITS/configs/tts_infer.yaml"]


def save_path(key: str, value: Path) -> None:
    from dotenv import set_key
    set_key(str(ROOT / ".env"), key, str(value), quote_mode="never")
    os.environ[key] = str(value)


def show_paths(paths: dict[str, Path | None]) -> None:
    print("Local paths (install folders: .env; the rest: CONFIG.toml [files]):")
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
    cmd = voice_server_cmd(engine, paths["SPEAKERS_DIR"], port, os.environ.get("VOICE_CHARACTER", ""))
    _launch("voice server", cmd, engine, ping, paths, "voice-server.log")


def start_sovits_server(paths: dict[str, Path | None], sovits_url: str) -> None:
    """Upstream GPT-SoVITS api_v2 for /voice sovits (Ireil, YJ, trained voices)."""
    if not sovits_url:
        return
    port = urlparse(sovits_url).port or 9880
    probe = sovits_url.rstrip("/") + "/docs"
    if _ok(probe):
        print(f"  ok  GPT-SoVITS already up on :{port}")
        return
    engine = paths["SOVITS_ENGINE_DIR"]
    if engine is None or not (engine / "api_v2.py").is_file():
        print(f"  --  GPT-SoVITS not installed at {engine}: run python -m kitten.setup_sovits")
        return
    _launch("GPT-SoVITS", sovits_server_cmd(engine, port), engine, probe, paths, "sovits.log")


def _launch(what: str, cmd: list[str], cwd: Path, probe: str,
            paths: dict[str, Path | None], log_name: str) -> None:
    log_dir = paths["LOG_DIR"] or ROOT / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log = open(log_dir / log_name, "w", encoding="utf-8")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(cmd, cwd=cwd, stdout=log, stderr=subprocess.STDOUT, creationflags=flags,
                     env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    print(f"  ..  {what} starting (log: {log_dir / log_name})")
    for _ in range(240):
        if _ok(probe):
            print(f"  ok  {what} ready")
            return
        time.sleep(1)
    print(f"  --  {what} not ready after 4 min; see {log_name}")


def main() -> int:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    from .config import CONFIG_FILE, apply_config_file
    apply_config_file()                     # CONFIG.toml fills what .env left unset
    paths = resolve_paths(dict(os.environ))
    if "--paths" in sys.argv:
        print(f"  {'CONFIG':<17} {CONFIG_FILE}  (launch settings; secrets stay in .env)")
        show_paths(paths)
        return 0
    os.chdir(ROOT)
    print("Starting Susu's services")
    start_docker()
    ensure_whisper(os.environ.get("EAR_URL", ""), os.environ.get("EAR_MODEL", ""))
    start_voice_server(paths, os.environ.get("AMIKA_URL", ""), ask=sys.stdin.isatty())
    start_sovits_server(paths, os.environ.get("SOVITS_URL", ""))
    if "--no-bot" in sys.argv:
        return 0
    print("\nChecking her (each voice speaks one line)")
    subprocess.call([sys.executable, "-m", "kitten", "--check"], cwd=ROOT)
    print()
    return subprocess.call([sys.executable, "-m", "kitten"], cwd=ROOT)


if __name__ == "__main__":
    sys.exit(main())
