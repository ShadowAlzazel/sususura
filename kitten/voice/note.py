"""Voice notes: her words as a real Discord voice message (Ogg Opus + waveform)."""
from __future__ import annotations

import base64
import json
import random
import struct
from dataclasses import dataclass

import numpy as np

from .mouth import FRAME, whole_frames
from .tts import to_discord

SR = 48_000
SAMPLES_PER_FRAME = 960          # 20 ms
PRE_SKIP = 312                   # libopus encoder lookahead at 48 kHz
PACKETS_PER_PAGE = 50            # one second of audio per Ogg page
VOICE_MESSAGE_FLAG = 1 << 13
FILENAME = "voice-message.ogg"
SOMETIMES = 0.3                  # share of DM replies that are voice notes on "sometimes"
SETTING = {"off": 0, "sometimes": 1, "always": 2}


@dataclass
class VoiceNote:
    ogg: bytes
    seconds: float
    waveform: bytes              # up to 256 amplitudes, 0-255


def wants_note(person, rng=random, share: float = SOMETIMES) -> bool:
    """Does this reply go out as a voice note? Their /settings choice decides."""
    if person.voice_notes >= 2:
        return True
    return person.voice_notes == 1 and rng.random() < share


def make(pcm: np.ndarray, sr: int, encoder=None) -> VoiceNote:
    """int16 mono at any rate -> a voice note."""
    audio = to_discord(pcm, sr)
    return VoiceNote(ogg_opus(audio, encoder), len(audio) / 4 / SR, waveform(audio))


def ogg_opus(audio: bytes, encoder=None) -> bytes:
    """48 kHz stereo s16le -> an Ogg Opus file."""
    if encoder is None:
        from discord.opus import Encoder
        encoder = Encoder()
    samples = len(audio) // 4
    padded = whole_frames(audio)
    packets = [encoder.encode(padded[i:i + FRAME], SAMPLES_PER_FRAME)
               for i in range(0, len(padded), FRAME)]
    serial = 0x5355_5355
    head = b"OpusHead" + struct.pack("<BBHIhB", 1, 2, PRE_SKIP, SR, 0, 0)
    vendor = b"sususura"
    tags = b"OpusTags" + struct.pack("<I", len(vendor)) + vendor + struct.pack("<I", 0)
    out = [_page([head], 0, serial, 0, bos=True), _page([tags], 0, serial, 1)]
    seq, done, chunk, segs = 2, 0, [], 0
    for i, pkt in enumerate(packets):
        need = len(pkt) // 255 + 1
        if chunk and (segs + need > 255 or len(chunk) == PACKETS_PER_PAGE):
            out.append(_page(chunk, PRE_SKIP + done * SAMPLES_PER_FRAME, serial, seq))
            seq, chunk, segs = seq + 1, [], 0
        chunk.append(pkt)
        segs += need
        done += 1
    out.append(_page(chunk, PRE_SKIP + samples, serial, seq, eos=True))
    return b"".join(out)


def waveform(audio: bytes, points: int = 256) -> bytes:
    """Peak loudness per slice, 0-255, the bars Discord draws."""
    a = np.abs(np.frombuffer(audio[: len(audio) - len(audio) % 2], dtype="<i2").astype(np.float32))
    if a.size == 0:
        return b"\0"
    n = min(points, a.size)
    peaks = np.array([s.max() for s in np.array_split(a, n)])
    return (np.clip(peaks / 32768.0, 0, 1) * 255).astype(np.uint8).tobytes()


def upload_form(note: VoiceNote) -> list[dict]:
    """The multipart form that posts a voice message (no text allowed alongside)."""
    payload = {
        "flags": VOICE_MESSAGE_FLAG,
        "attachments": [{
            "id": "0", "filename": FILENAME,
            "duration_secs": round(note.seconds, 2),
            "waveform": base64.b64encode(note.waveform).decode(),
        }],
    }
    return [
        {"name": "payload_json", "value": json.dumps(payload)},
        {"name": "files[0]", "value": note.ogg, "filename": FILENAME, "content_type": "audio/ogg"},
    ]


# ----------------------------------------------------------------- ogg pages

def _crc_table() -> list[int]:
    table = []
    for i in range(256):
        r = i << 24
        for _ in range(8):
            r = ((r << 1) ^ 0x04C11DB7) if r & 0x80000000 else (r << 1)
        table.append(r & 0xFFFFFFFF)
    return table


_CRC = _crc_table()


def ogg_crc(data: bytes) -> int:
    crc = 0
    for b in data:
        crc = ((crc << 8) & 0xFFFFFFFF) ^ _CRC[((crc >> 24) & 0xFF) ^ b]
    return crc


def _page(packets: list[bytes], granule: int, serial: int, seq: int, *,
          bos: bool = False, eos: bool = False) -> bytes:
    lacing = []
    for p in packets:
        lacing += [255] * (len(p) // 255) + [len(p) % 255]
    if len(lacing) > 255:
        raise ValueError("too many segments for one Ogg page")
    flags = (2 if bos else 0) | (4 if eos else 0)
    header = b"OggS" + struct.pack("<BBqIIIB", 0, flags, granule, serial, seq, 0, len(lacing))
    page = header + bytes(lacing) + b"".join(packets)
    crc = ogg_crc(page)
    return page[:22] + struct.pack("<I", crc) + page[26:]
