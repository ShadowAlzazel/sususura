"""The doctor page: a read-only look at what's really running, on 127.0.0.1 while she runs.

GET /            the page (doctor.html)
GET /api/status  one JSON snapshot: her, every service probed live, voices, people, settings
"""
from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

from .voice.note import SETTING as NOTE_SETTING

logger = logging.getLogger("kitten.doctor")
ROOT = Path(__file__).resolve().parents[1]
PAGE = Path(__file__).with_name("doctor.html")
STARTED = time.time()
NOTE_WORDS = {v: k for k, v in NOTE_SETTING.items()}


def _root(url: str) -> str:
    u = urlparse(url)
    return f"{u.scheme}://{u.netloc}" if u.netloc else ""


def _local(url: str) -> bool:
    return urlparse(url).hostname in ("127.0.0.1", "localhost", "::1")


def commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True, timeout=3).stdout.strip()
    except Exception:
        return ""


def services(cfg) -> list[dict]:
    """(what it is, base url, path to probe, page to link). Only what .env turns on."""
    out = [
        ("Kokoro", "default voice", cfg.kokoro_url, "/models", _root(cfg.kokoro_url) + "/docs"),
        ("GPT-SoVITS", "/voice sovits", cfg.sovits_url, "/docs", cfg.sovits_url.rstrip("/") + "/docs"),
        ("Amika server", "/voice amika", cfg.amika_url, "/ping", cfg.amika_url.rstrip("/") + "/api/health"),
        ("Whisper", "her ears on calls", cfg.ear_url, "/models", _root(cfg.ear_url) + "/docs"),
    ]
    if cfg.brain == "openai" and _local(cfg.brain_url):
        out.append(("Local brain", cfg.brain_model or "?", cfg.brain_url, "/models", ""))
    return [dict(name=n, what=w, base=b.rstrip("/"), probe=p, link=l) for n, w, b, p, l in out if b]


async def probe(http: httpx.AsyncClient, svc: dict) -> dict:
    t = time.monotonic()
    try:
        r = await http.get(svc["base"] + svc["probe"], timeout=3)
        up = r.status_code < 500
        note = "" if up else f"HTTP {r.status_code}"
    except Exception as err:
        up, note = False, type(err).__name__
    return {"name": svc["name"], "what": svc["what"], "up": up, "ms": round((time.monotonic() - t) * 1000),
            "link": svc["link"] if up else "", "note": note}


def _ago(t: float, now: float) -> str:
    if not t:
        return "never"
    s = now - t
    return "just now" if s < 60 else f"{s / 60:.0f} min ago" if s < 3600 else \
        f"{s / 3600:.0f} h ago" if s < 86400 else f"{s / 86400:.0f} d ago"


async def snapshot(bot, http: httpx.AsyncClient, now: float | None = None) -> dict:
    """Everything the page shows. No token, key or chat text ever goes in here; her own
    journal (thoughts, stories, plans) does, since this page only opens on this computer."""
    now = now or time.time()
    cfg, voices, heart = bot.cfg, bot.voices, bot.heart
    dress = heart.wardrobe.latest
    user = getattr(bot, "user", None)
    probed = await asyncio.gather(*(probe(http, s) for s in services(cfg)))
    ready = bot.is_ready()
    call = bot.phone.call
    people = []
    watch = getattr(bot, "watch", None)
    for p in heart.memory.people():
        game = watch.since.get(p.user_id) if watch else None
        people.append({
            "name": p.name, "owner": p.user_id == cfg.owner_id, "allowed": cfg.allows(p.user_id),
            "voice": p.voice or voices.default or "none", "voice_id": p.voice_id or "default",
            "voice_notes": NOTE_WORDS.get(p.voice_notes, "off"), "nudges": p.nudges, "calls": p.calls,
            "quiet": f"{p.quiet_from}:00–{p.quiet_to}:00 (UTC{p.tz_offset:+d})",
            "dress": f"v{p.dress}" if p.dress else "latest", "seen": _ago(p.last_seen, now),
            "playing": f"{game[0]} · {_ago(game[1], now).replace(' ago', '')}" if game else ""})
    return {
        "susu": {
            "name": user.display_name if user else dress.name, "avatar": str(user.display_avatar.url)
            if user else "", "online": ready, "ping_ms": round(bot.latency * 1000) if ready else None,
            "up": _ago(STARTED, now).replace(" ago", "").replace("just now", "under a minute"),
            "dress": dress.tag, "brain": cfg.brain_name(), "commit": getattr(bot, "commit", ""),
            "mood": heart.mood.now(heart.memory.people(), now)[0],
            "home": bot.home.name if getattr(bot, "home", None) else "not found"},
        "services": list(probed),
        "voices": {"engines": list(voices.backends), "default": voices.default or "none",
                   "speakers": voices.suggest("sovits", limit=100)},
        "call": {"with": heart.memory.person(call.user_id).name, "room": call.room.name, "for": _ago(call.started, now)
                 .replace(" ago", "")} if call else None,
        "people": people,
        "journal": [{"kind": r["kind"], "about": heart.memory.person(r["user_id"]).name,
                     "when": _ago(r["at"], now), "text": r["text"]} for r in heart.memory.journal(6)],
        "settings": [
            ["discord token", "set" if cfg.token else "missing"],
            ["brain key", "set" if (cfg.anthropic_key or cfg.brain_key) else "missing"],
            ["allow-listed", f"owner + {len(cfg.allowed)}"],
            ["presence (see games)", "on" if cfg.presence else "off: turn on the Presence and Server Members "
             "intents in the Developer Portal" if cfg.presence_refused else "off"],
            ["default voice", cfg.default_voice],
            ["answer after silence", f"{cfg.endpoint_ms} ms"],
            ["hang up after", f"{cfg.hangup_after_s} s alone"],
            ["nudges", f"max {cfg.nudge_max_per_day}/day, {cfg.nudge_min_gap_h:g} h apart"],
            ["journal (jsonl)", f"{heart.memory.jsonl.lines_today(now)} lines today"
             if cfg.journal_dir else "off"],
            ["idle thinking", f"max {cfg.muse_per_day}/day, {cfg.muse_every_min:g} min apart"
             if cfg.muse_per_day else "off"],
            ["prompt", f"last {cfg.tuning.history_turns} messages + {cfg.tuning.notes_in_prompt} notes"],
            ["reply limit", f"{cfg.tuning.reply_max_tokens} tokens texted, {cfg.tuning.spoken_max_tokens} spoken"],
        ],
        "paths": [["speakers", str(Path(cfg.speakers_dir).resolve())],
                  ["database", str(Path(cfg.db_path).resolve())],
                  ["journal", str(Path(cfg.journal_dir).resolve()) if cfg.journal_dir else "off"],
                  ["logs", str(Path(os.environ.get("LOG_DIR") or "logs").resolve())]],
    }


async def start(bot, port: int):
    """Serve the page on 127.0.0.1 only. Returns the runner, or None when off."""
    if not port:
        return None
    from aiohttp import web                       # comes with discord.py
    http = httpx.AsyncClient()

    async def page(_):
        return web.FileResponse(PAGE)

    async def status(_):
        return web.json_response(await snapshot(bot, http))

    app = web.Application()
    app.router.add_get("/", page)
    app.router.add_get("/api/status", status)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", port).start()
    except OSError as err:
        logger.warning("doctor page not started on :%s: %s", port, err)
        await runner.cleanup()
        return None
    logger.info("doctor page: http://127.0.0.1:%s", port)
    return runner
