"""Starts upstream GPT-SoVITS api_v2.py, unmodified, with one fix. Run by the engine's own python.

torchaudio >= 2.9 reads audio only through torchcodec, which isn't installed (and needs FFmpeg
DLLs on Windows), so every reference clip failed with a 400. Without torchcodec, torchaudio.load
reads through soundfile instead. Stdlib only at import: this runs outside Susu's venv.

    <engine>/.venv/Scripts/python.exe <susu>/kitten/voice/sovits_launch.py -a 127.0.0.1 -p 9880
"""
from __future__ import annotations

import os
import runpy
import sys


def soundfile_load(sf, torch):
    """A torchaudio.load stand-in: (tensor channels x frames, sample rate), float32."""
    def load(uri, frame_offset=0, num_frames=-1, normalize=True, channels_first=True,
             format=None, buffer_size=4096, backend=None):
        data, sr = sf.read(uri, start=frame_offset, frames=num_frames, dtype="float32",
                           always_2d=True)
        t = torch.from_numpy(data.T.copy())
        return (t if channels_first else t.T), sr
    return load


def patch_torchaudio() -> bool:
    try:
        import torchaudio
    except ImportError:
        return False
    try:
        import torchcodec  # noqa: F401
        return False
    except Exception:
        pass
    import soundfile
    import torch
    torchaudio.load = soundfile_load(soundfile, torch)
    return True


def main(argv: list[str]) -> None:
    engine = os.getcwd()
    sys.path[0] = engine                 # not this folder: its tts.py etc. would shadow theirs
    if patch_torchaudio():
        print("sovits_launch: torchaudio.load reads through soundfile (no torchcodec)", flush=True)
    sys.argv = ["api_v2.py", *argv]
    runpy.run_path(os.path.join(engine, "api_v2.py"), run_name="__main__")


if __name__ == "__main__":
    main(sys.argv[1:])
