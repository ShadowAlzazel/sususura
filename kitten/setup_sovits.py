"""python -m kitten.setup_sovits [--cpu] [--dir PATH] [--dry-run]

Installs upstream GPT-SoVITS (MIT) for /voice sovits: a pinned checkout, its own venv, and the
pretrained models it needs. Nothing from OpenAmika or MekaHime. Safe to run again.
"""
from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/RVC-Boss/GPT-SoVITS"
COMMIT = "b4570b876f5c086819ba84e3215472733c6a7b70"   # same pin OpenAmika tested
TORCH = ["torch==2.9.1", "torchaudio==2.9.1"]
TORCH_INDEX = {"cu128": "https://download.pytorch.org/whl/cu128",
               "cpu": "https://download.pytorch.org/whl/cpu"}
# lj1995/GPT-SoVITS (MIT): what v2ProPlus inference loads
PRETRAINED = ["chinese-hubert-base/*", "chinese-roberta-wwm-ext-large/*", "gsv-v2final-pretrained/*",
              "v2Pro/*", "sv/*", "s1v3.ckpt"]
DEFAULT_URL = "http://127.0.0.1:9880"

FETCH_MODELS = """
import sys, zipfile
from pathlib import Path
from huggingface_hub import hf_hub_download, snapshot_download
engine = Path(sys.argv[1])
snapshot_download("lj1995/GPT-SoVITS", local_dir=engine / "GPT_SoVITS" / "pretrained_models",
                  allow_patterns=sys.argv[2:])
text = engine / "GPT_SoVITS" / "text"
if not (text / "G2PWModel").is_dir():
    z = hf_hub_download("XXXXRT/GPT-SoVITS-Pretrained", "G2PWModel.zip")
    zipfile.ZipFile(z).extractall(text)
import nltk
for pkg in ("averaged_perceptron_tagger_eng", "cmudict"):
    nltk.download(pkg, quiet=True)
print("models ok")
"""


def default_python() -> list[str]:
    return ["py", "-3.11"] if os.name == "nt" else ["python3.11"]


def steps(engine: Path, device: str, python: list[str]) -> list[tuple[str, list[str], Path | None]]:
    """(what, command, cwd). Each one is skipped or harmless when already done."""
    from .start import venv_python
    py = str(venv_python(engine))
    pip = [py, "-m", "pip", "install"]
    out: list[tuple[str, list[str], Path | None]] = []
    if not (engine / ".git").is_dir():
        out.append(("clone GPT-SoVITS", ["git", "clone", REPO, str(engine)], None))
    out += [
        ("fetch the pinned commit", ["git", "fetch", "origin", COMMIT], engine),
        ("check out the pinned commit", ["git", "checkout", "--detach", COMMIT], engine),
    ]
    if not (engine / ".venv").is_dir():
        out.append(("make its venv", [*python, "-m", "venv", str(engine / ".venv")], None))
    out += [
        ("upgrade pip", [*pip, "--upgrade", "pip"], engine),
        (f"torch ({device})", [*pip, *TORCH, "--index-url", TORCH_INDEX[device]], engine),
        ("extra requirements", [*pip, "-r", "extra-req.txt", "--no-deps"], engine),
        ("requirements", [*pip, "-r", "requirements.txt", "huggingface_hub"], engine),
        ("pretrained models", [py, "-c", FETCH_MODELS, str(engine), *PRETRAINED], engine),
    ]
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", help="where to install (default: SOVITS_ENGINE_DIR or .weights/engine)")
    ap.add_argument("--cpu", action="store_true", help="CPU torch (slow; no NVIDIA GPU)")
    ap.add_argument("--python", help='python to build the venv with (default: "py -3.11" on Windows)')
    ap.add_argument("--dry-run", action="store_true", help="print the steps, run nothing")
    args = ap.parse_args(argv)

    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    raw = args.dir or os.environ.get("SOVITS_ENGINE_DIR") or ".weights/engine"
    engine = Path(raw).expanduser()
    engine = engine if engine.is_absolute() else ROOT / engine
    python = shlex.split(args.python) if args.python else default_python()
    device = "cpu" if args.cpu else "cu128"

    todo = steps(engine, device, python)
    for i, (what, cmd, cwd) in enumerate(todo, 1):
        print(f"[{i}/{len(todo)}] {what}")
        if args.dry_run:
            print("     " + " ".join(cmd if "-c" not in cmd else cmd[:2] + ["<fetch models>"]))
            continue
        if "-r" in cmd and cwd and not (cwd / cmd[cmd.index("-r") + 1]).is_file():
            print("     (not in this version, skipped)")
            continue
        if subprocess.call(cmd, cwd=cwd) != 0:
            print(f"failed at: {what}. Fix it and run this again; finished steps are quick.")
            return 1
    if args.dry_run:
        return 0

    from dotenv import set_key
    env = ROOT / ".env"
    if env.exists():
        set_key(str(env), "SOVITS_ENGINE_DIR", str(engine), quote_mode="never")
        if not os.environ.get("SOVITS_URL"):
            set_key(str(env), "SOVITS_URL", DEFAULT_URL, quote_mode="never")
    print(f"\nGPT-SoVITS is ready in {engine}. Start_Susu.bat starts it now;")
    print("pick a voice with /voice backend:sovits voice_id:<folder in .weights/speakers>.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
