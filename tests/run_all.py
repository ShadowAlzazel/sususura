"""Every offline check. No Discord, no model, no network: python tests/run_all.py"""
from __future__ import annotations

import asyncio
import io
import json
import sys
import time
import traceback
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kitten import render                                    # noqa: E402
from kitten.brain import ThinkFilter, for_claude, make_brain    # noqa: E402
from kitten.config import Config                             # noqa: E402
from kitten.dress import Wardrobe                            # noqa: E402
from kitten.games import Game, Table, rps_round              # noqa: E402
from kitten.heart import Heart                               # noqa: E402
from kitten.memory import Memory                             # noqa: E402
from kitten.mood import Mood                                 # noqa: E402
from kitten.idle import Watch, may_glance, may_muse, pick_muse  # noqa: E402
from kitten.nudges import may_nudge                          # noqa: E402
from kitten.voice import sink as sinkmod                     # noqa: E402
from kitten.voice.tts import Voices, decode_wav, to_discord  # noqa: E402

def documented_settings() -> set[str]:
    """Every setting a person can find: secrets in .env.example, the rest in CONFIG.toml."""
    from kitten.config import CONFIG_FILE, config_file_values
    env = {ln.split("=")[0].strip() for ln in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()}
    return env | set(config_file_values(CONFIG_FILE))


CHECKS = []


def check(fn):
    CHECKS.append(fn)
    return fn


class ScriptedBrain:
    """Streams a fixed reply in small pieces; remembers what it was asked."""

    def __init__(self, *replies: str):
        self.replies = list(replies)
        self.asked: list[list[dict]] = []

    async def stream(self, messages, **kw):
        self.asked.append(messages)
        text = self.replies.pop(0) if self.replies else "mrrp"
        for i in range(0, len(text), 3):
            yield text[i:i + 3]
            await asyncio.sleep(0)

    async def complete(self, messages, **kw):
        return "".join([p async for p in self.stream(messages)])


def heart(*replies) -> Heart:
    return Heart(ScriptedBrain(*replies), Memory(":memory:"), Wardrobe(ROOT / "dress"))


# ------------------------------------------------------------------ dress

@check
def dress_loads_and_pins_people_to_the_version_they_met():
    h = heart()
    assert h.wardrobe.latest.name == "Susu"
    p = h.meet(1, "sam")
    assert p.dress == h.wardrobe.latest.version
    assert h.dress_for(p).tag == "susu.v1"


@check
def dress_refuses_a_file_whose_name_and_version_disagree():
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="kitten-dress-"))
    src = (ROOT / "dress" / "susu.v1.toml").read_text(encoding="utf-8")
    (tmp / "susu.v2.toml").write_text(src, encoding="utf-8")                     # says version = 1 inside
    try:
        Wardrobe(tmp)
    except ValueError:
        return
    finally:
        (tmp / "susu.v2.toml").unlink()
    raise AssertionError("mismatched dress version was accepted")


# ----------------------------------------------------------------- render

@check
def texts_split_a_reply_into_a_few_messages_like_a_person():
    msgs = render.texts("omg hi\n\nwait\nyou're back\nwhere were u\nalso snacks??")
    assert msgs == ["omg hi", "wait", "you're back", "where were u also snacks??"], msgs
    long = render.texts("a " * 1500)
    assert all(len(m) <= render.DISCORD_LIMIT for m in long)


@check
def speakable_strips_what_a_tts_would_read_out_loud():
    s = render.speakable("*purrs* hiii :3 🐱 check https://x.y **now** <:cat:123>")
    assert s == "hiii check a link now", repr(s)


@check
def the_system_prompt_carries_boundaries_last_and_voice_style_on_calls():
    h = heart()
    p = h.meet(1, "sam")
    d = h.dress_for(p)
    voice = render.system(d, p, ["has a cat named Bean"], place="dm", medium=render.VOICE, activity="Minecraft")
    assert "voice call" in voice and "Bean" in voice and "Minecraft" in voice
    assert voice.rstrip().endswith(d.boundaries)
    assert d.text_style not in voice



@check
def the_hour_in_her_prompt_has_no_leading_zero_and_works_on_windows():
    h = heart()
    p = h.meet(1, "sam")                                       # tz_offset 0
    nine_am = 1_700_000_000 - (1_700_000_000 % 86400) + 9 * 3600
    sys = render.system(h.dress_for(p), p, [], place="dm", medium=render.TEXT, now=nine_am)
    assert "around 9 AM" in sys, sys
    assert "%-" not in (ROOT / "kitten" / "render.py").read_text(encoding="utf-8"), "%-I is Linux-only"

@check
def think_tags_never_reach_her_reply_even_split_across_pieces():
    f = ThinkFilter()
    out = "".join(f.feed(p) for p in ["hi <thi", "nk>secret plan</th", "ink> there", " :3"]) + f.flush()
    assert out == "hi  there :3", repr(out)



@check
def claude_gets_one_system_prompt_and_a_user_turn_first():
    system, msgs = for_claude([
        {"role": "system", "content": "be susu"},
        {"role": "assistant", "content": "hiii did u eat"},     # a DM she opened herself
        {"role": "user", "content": "yes"},
        {"role": "assistant", "content": ""},
    ])
    assert system == "be susu"
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"], msgs
    assert msgs[0]["content"] == render.CONVO_OPENS


@check
def brain_anthropic_picks_claude_and_needs_only_its_key():
    import os
    cfg = Config(token="x", owner_id=1, home_guild_id=2, brain="anthropic")
    assert any("ANTHROPIC_API_KEY" in p for p in cfg.problems())
    cfg.anthropic_key = "k"
    assert cfg.problems() == [], "BRAIN_MODEL isn't needed for Claude"
    assert type(make_brain(cfg)).__name__ == "ClaudeBrain"
    assert make_brain(cfg).model == "claude-haiku-5-5"
    old = dict(os.environ)
    try:
        os.environ.update(BRAIN="anthropic", ANTHROPIC_KEY="k2")
        os.environ.pop("ANTHROPIC_API_KEY", None)
        assert Config.from_env().anthropic_key == "k2", "the ANTHROPIC_KEY spelling works too"
    finally:
        os.environ.clear()
        os.environ.update(old)
    assert type(make_brain(Config(brain_model="m"))).__name__ == "Brain"


@check
def claude_is_never_sent_a_temperature_haiku_rejects_it():
    class FakeStream:
        def __init__(self, kw):
            FakeStream.kw = kw

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        @property
        async def text_stream(self):
            for piece in ("hi <thi", "nk>hmm</think>", " :3"):
                yield piece

        async def get_final_message(self):
            import types
            return types.SimpleNamespace(stop_reason="end_turn", usage=types.SimpleNamespace(
                input_tokens=160, output_tokens=7, cache_read_input_tokens=0, cache_creation_input_tokens=2003))

    cfg = Config(brain="anthropic", anthropic_key="k")
    b = make_brain(cfg)
    b.client.messages.stream = lambda **kw: FakeStream(kw)
    meta = {}
    out = asyncio.run(b.complete([{"role": "user", "content": "hey"}], temperature=1.0, max_tokens=12, meta=meta))
    assert out == "hi  :3", repr(out)
    assert meta["usage"] == {"prompt_tokens": 2163, "completion_tokens": 7, "cache_read_tokens": 0,
                             "cache_write_tokens": 2003} and meta["finish"] == "stop", meta
    assert meta["brain_notes"] == ["this model takes no temperature; it was not sent"]
    assert "temperature" not in FakeStream.kw and FakeStream.kw["max_tokens"] == 12
    assert FakeStream.kw["model"] == "claude-haiku-5-5"


@check
def logs_land_in_a_gitignored_folder_on_disk():
    import logging
    import tempfile
    from kitten.__main__ import setup_logging
    root = logging.getLogger()
    before = list(root.handlers)
    tmp = Path(tempfile.mkdtemp(prefix="kitten-logs-")) / "logs"
    try:
        path = setup_logging(str(tmp))
        logging.getLogger("kitten.sink").info("ears test")
        for h in root.handlers:
            h.flush()
        assert path == tmp / "kitten.log" and "ears test" in path.read_text(encoding="utf-8")
    finally:
        for h in root.handlers[len(before):]:
            root.removeHandler(h)
            h.close()
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").split()
    assert "logs/" in ignored, "logs must never be committed"

# ----------------------------------------------------------------- memory

@check
def forget_removes_every_trace_of_a_person():
    m = Memory(":memory:")
    m.person(5, "kit")
    m.say(99, 5, "user", "hi")
    m.note(5, "likes ramen")
    m.nudged(5)
    m.jot(5, "story", "a tiny story about kit")
    m.note(5, "a ramen photo", kind="saw")
    m.note(5, "big exam", kind="episode", due="2026-12-18")
    m.keep("wrapped:5", "3")
    m.forget(5)
    assert m.state("wrapped:5") is None
    for t in ("people", "turns", "notes", "nudge_log", "journal"):
        assert m.db.execute(f"SELECT count(*) FROM {t} WHERE user_id=5").fetchone()[0] == 0, t


@check
def every_turn_and_thought_lands_in_the_jsonl_journal_and_forget_scrubs_it_there_too():
    import tempfile
    import httpx
    from kitten.brain import Brain
    from kitten.journal import Journal
    sse = "".join(f"data: {json.dumps(c)}\n\n" for c in (
        {"choices": [{"delta": {"content": "hi <think>x</think>there 😄"}}]},
        {"choices": [{"delta": {}, "finish_reason": "stop"}]},
        {"choices": [], "usage": {"prompt_tokens": 40, "completion_tokens": 5,
                                  "prompt_tokens_details": {"cached_tokens": 32}}})) + "data: [DONE]\n\n"
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        return httpx.Response(200, text=sse)

    with tempfile.TemporaryDirectory() as d:
        brain = Brain("http://127.0.0.1:1/v1", "qwen")
        brain.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        m = Memory(":memory:", Journal(d, session="20261201T063341"))
        h = Heart(brain, m, Wardrobe(ROOT / "dress"))

        async def go():
            p = h.meet(1, "ShadowAlzazel")
            m.note(1, "likes elves")
            assert await h.say_once(p, 77, "Hi") == "hi there 😄"
            await h.muse(p, "story")
            h.meet(2, "sam")
            await h.say_once(m.person(2), 78, "yo")
        asyncio.run(go())
        assert seen[0]["stream_options"] == {"include_usage": True}
        files = list(Path(d).glob("*.jsonl"))
        lines = [json.loads(x) for x in files[0].read_text(encoding="utf-8").splitlines()]
        assert len(files) == 1 and len(lines) == 5, lines
        you, her, story = lines[:3]
        assert you["role"] == "user" and you["content"] == "Hi" and you["user"] == "ShadowAlzazel"
        assert you["origin"] == "[DISCORD:TEXT]" and you["surface"] == "discord" and you["room"] == "77"
        assert you["session"] == "20261201T063341" and you["iso"].endswith("+00:00")
        assert her["content"] == "hi there 😄" and "😄" in files[0].read_text(encoding="utf-8"), "kept as said"
        assert her["model"] == "qwen" and her["finish"] == "stop" and her["recalled"] == [1]
        assert her["usage"] == {"prompt_tokens": 40, "completion_tokens": 5, "cache_read_tokens": 32,
                                "cache_write_tokens": 0} and her["latency_ms"] >= 0
        assert story["origin"] == "[IDLE:STORY]" and story["medium"] == "private"
        assert m.jsonl.lines_today() == 5
        m.forget(1)
        left = [json.loads(x) for x in files[0].read_text(encoding="utf-8").splitlines()]
        assert [x["user"] for x in left] == ["sam", "sam"], "forget left lines in the journal"


@check
def a_journal_that_cant_be_written_never_stops_a_reply():
    import tempfile
    from kitten.journal import Journal
    with tempfile.TemporaryDirectory() as d:
        blocker = Path(d) / "file"
        blocker.write_text("x")
        m = Memory(":memory:", Journal(blocker / "journal"))          # a folder under a file: unwritable
        m.person(1, "a")
        m.say(5, 1, "user", "hi")
        assert m.recent(5)[0]["text"] == "hi"


@check
def notes_dedupe_and_reinforce_instead_of_piling_up():
    m = Memory(":memory:")
    assert m.note(1, "- plays Valorant")
    assert not m.note(1, "plays valorant")
    m.note(1, "has a dog")
    assert m.notes(1)[0] == "plays Valorant"


@check
def quiet_hours_wrap_past_midnight():
    m = Memory(":memory:")
    p = m.person(1, "a")                    # 23 -> 9, UTC
    day = 1_700_000_000 - (1_700_000_000 % 86400)
    assert p.quiet(day + 23.5 * 3600) and p.quiet(day + 2 * 3600)
    assert not p.quiet(day + 12 * 3600)


# ------------------------------------------------------------------ heart

@check
def a_reply_is_recorded_on_both_sides_and_history_feeds_the_next_turn():
    async def go():
        h = heart("hiii sam!!", "you said hi already silly")
        p = h.meet(1, "sam")
        assert await h.say_once(p, 10, "hi") == "hiii sam!!"
        await h.say_once(p, 10, "hi again")
        roles = [m["role"] for m in h.brain.asked[1]]
        assert roles == ["system", "user", "assistant", "user"], roles
    asyncio.run(go())


@check
def server_turns_carry_the_speakers_name_dms_dont():
    async def go():
        h = heart("a", "b")
        p = h.meet(1, "sam")
        await h.say_once(p, 10, "yo", server=True)
        await h.say_once(p, 11, "yo")
        assert h.memory.recent(10)[0]["text"] == "sam: yo"
        assert h.memory.recent(11)[0]["text"] == "yo"
    asyncio.run(go())


@check
def a_barged_in_reply_keeps_only_what_she_actually_said():
    async def go():
        h = heart("one two three four five six")
        p = h.meet(1, "sam")
        stream = h.reply(p, 10, "talk")
        got = ""
        async for piece in stream:
            got += piece
            if len(got) >= 6:
                break
        await stream.aclose()
        said = [r["text"] for r in h.memory.recent(10) if r["role"] == "assistant"]
        assert said == [got], (said, got)
    asyncio.run(go())


@check
def note_taking_files_new_facts_and_skips_none():
    async def go():
        h = heart("ok", "- has a cat named Bean\n- likes horror games", "NONE")
        p = h.meet(1, "sam")
        await h.say_once(p, 10, "my cat bean says hi")
        assert await h.take_notes(p) == ["has a cat named Bean", "likes horror games"]
        assert await h.take_notes(p) == []
    asyncio.run(go())


# ------------------------------------------------------------------ games

@check
def rps_keeps_score_from_their_side():
    import random
    g = Game("rps")
    mine, result = rps_round(g, "rock", random.Random(3))
    expect = {"scissors": "win", "paper": "lose", "rock": "tie"}[mine]
    assert result == expect and sum(g.score.values()) == (0 if result == "tie" else 1)


@check
def a_game_left_alone_for_half_an_hour_ends_itself():
    t = Table()
    g = t.start(1, Game("wyr"))
    g.touched = time.time() - 31 * 60
    assert t.get(1) is None


@check
def a_game_scene_reaches_her_prompt_before_the_boundaries():
    async def go():
        h = heart("is it a cat?", "warmer!")
        p = h.meet(1, "sam")
        h.games.start(10, Game("twenty", secret="a teapot", asked=-1))
        await h.say_once(p, 10, render.play_opener("twenty"))
        await h.say_once(p, 10, "is it alive?")
        first, second = (m[0]["content"] for m in h.brain.asked)
        assert "a teapot" in first and "question 0 of 20" in first and "question 1 of 20" in second
        assert first.index("## Game") < first.index("## Boundaries")
        dress = h.dress_for(p)
        for g in (Game("pretend", title="Valorant"), Game("wyr"), Game("rps")):
            assert render.scene(g, dress), g.kind
        assert "Valorant" in render.scene(Game("pretend", title="Valorant"), dress)
    asyncio.run(go())


@check
def prompts_and_stage_directions_live_only_in_render():
    import re
    cue = re.compile(r'f?"\[[A-Za-z][^"\]]* [^"\]]*\]"')        # "[they just joined the call]"
    sys_prompt = re.compile(r'"role":\s*"system",\s*"content":\s*f?"')
    for path in (ROOT / "kitten").rglob("*.py"):
        if path.name == "render.py":
            continue
        src = path.read_text(encoding="utf-8")
        assert not cue.search(src), f"{path.name}: {cue.search(src).group()}"
        assert not sys_prompt.search(src), f"{path.name} writes a system prompt"

# ----------------------------------------------------------------- nudges

@check
def nudges_respect_opt_in_quiet_hours_caps_and_gaps():
    cfg = Config(nudge_min_gap_h=6, nudge_max_per_day=2)
    m = Memory(":memory:")
    noon = 1_700_000_000 - (1_700_000_000 % 86400) + 12 * 3600
    p = m.person(1, "a")
    assert not may_nudge(cfg, p, m, now=noon), "opted out by default"
    m.set(1, nudges=1, last_seen=noon - 5 * 3600)
    assert may_nudge(cfg, m.person(1), m, now=noon)
    assert not may_nudge(cfg, m.person(1), m, now=noon + 13 * 3600), "1am is quiet"
    m.set(1, last_nudge=noon - 3600)
    assert not may_nudge(cfg, m.person(1), m, now=noon), "too soon after the last one"
    m.set(1, last_seen=noon - 60, last_nudge=0)
    assert not may_nudge(cfg, m.person(1), m, now=noon), "we were just talking"
    assert may_nudge(cfg, m.person(1), m, activity="Minecraft", now=noon), "a game starting is news"


@check
def a_long_game_gets_a_glance_but_not_mid_chat_on_a_call_or_twice_in_two_hours():
    cfg = Config(nudge_max_per_day=3)
    m = Memory(":memory:")
    noon = 1_700_000_000 - (1_700_000_000 % 86400) + 12 * 3600
    m.person(1, "a")
    m.set(1, nudges=1, last_seen=noon - 3 * 3600)
    w = Watch()
    assert w.seen(1, "Minecraft", noon - 3600) and not w.seen(1, "Minecraft", noon), "same game isn't news"
    assert w.minutes(1, noon) == 60
    look = dict(on_call=False, now=noon, roll=0.0)
    assert may_glance(cfg, m.person(1), m, w, **look) == "Minecraft"
    assert may_glance(cfg, m.person(1), m, w, **{**look, "roll": 0.99}) is None, "only when she feels like it"
    assert may_glance(cfg, m.person(1), m, w, **{**look, "on_call": True}) is None, "on a call with her"
    m.set(1, last_seen=noon - 120)
    assert may_glance(cfg, m.person(1), m, w, **look) is None, "they're talking to her right now"
    m.set(1, last_seen=noon - 3 * 3600, last_nudge=noon - 3600)
    assert may_glance(cfg, m.person(1), m, w, **look) is None, "commented an hour ago"
    m.set(1, last_nudge=0)
    w.seen(1, "Celeste", noon - 300)
    assert may_glance(cfg, m.person(1), m, w, **look) is None, "a game five minutes in isn't 'still playing'"
    m.set(1, nudges=0)
    w.seen(1, "Minecraft", noon - 3600)
    assert may_glance(cfg, m.person(1), m, w, **look) is None, "never without opting in"
    assert not w.seen(1, None) and 1 not in w.since, "stopping clears the session"


@check
def she_thinks_only_when_idle_on_a_gap_and_under_the_daily_cap():
    import random
    cfg = Config(muse_every_min=20, muse_per_day=2)
    m = Memory(":memory:")
    now = time.time()
    m.person(1, "a")
    m.set(1, last_seen=now - 3600)
    people = m.people()
    go = dict(busy=False, now=now, roll=0.0)
    assert may_muse(cfg, m, people, **go)
    assert not may_muse(cfg, m, people, **{**go, "roll": 0.99}), "the timing wanders"
    assert not may_muse(cfg, m, people, **{**go, "busy": True}), "she's on a call"
    m.set(1, last_seen=now - 60)
    assert not may_muse(cfg, m, m.people(), **go), "someone is talking to her"
    m.set(1, last_seen=now - 3600)
    m.jot(1, "thought", "hm", at=now - 600)
    assert not may_muse(cfg, m, people, **go), "she just had a thought"
    m.jot(1, "thought", "hm", at=now - 7200)
    assert not may_muse(cfg, m, people, now=now + 1800, busy=False, roll=0.0), "two today is the cap"
    assert not may_muse(Config(muse_per_day=0), Memory(":memory:"), people, **go), "0 turns it off"
    m.person(2, "stranger")
    picks = {pick_muse(m.people(), now, random.Random(i))[0].name for i in range(30)}
    assert picks == {"a"}, "only people she's actually talked to"


@check
def a_thought_colours_her_next_reply_and_a_story_is_sent_once_in_a_nudge():
    async def go():
        h = heart("i hope sam's exam went okay", "a cat named bean\nwho ruled the moon", "NONE",
                  "hiii", "i wrote u a thing!! a cat named bean...", "hey you")
        p = h.meet(1, "sam")
        h.memory.set(1, last_seen=time.time() - 3600)
        assert await h.muse(p, "thought") == "i hope sam's exam went okay"
        assert await h.muse(p, "story") and await h.muse(p, "plan") is None, "NONE files nothing"
        await h.say_once(p, 10, "back!")
        sys = h.brain.asked[-1][0]["content"]
        assert "## On your mind" in sys and "exam went okay" in sys and "ruled the moon" in sys
        assert sys.index("## On your mind") < sys.index("## Boundaries"), "boundaries stay last"
        await h.opener(p)
        assert "ruled the moon" in h.brain.asked[-1][-1]["content"], "the story becomes the nudge"
        await h.opener(p)
        assert "ruled the moon" not in h.brain.asked[-1][-1]["content"], "a story is shared once"
        server = render.system(h.dress_for(p), p, [], place="server", medium=render.TEXT)
        assert "On your mind" not in server
    asyncio.run(go())


@check
def how_long_they_played_reaches_her_prompt():
    dress = Wardrobe(ROOT / "dress").latest
    p = Memory(":memory:").person(1, "a")
    started = render.nudge(dress, p, [], "hi", "Minecraft")[-1]["content"]
    still = render.nudge(dress, p, [], "hi", "Minecraft", 130)[-1]["content"]
    assert "started playing Minecraft" in started
    assert "Minecraft for about 2 hours" in still and "started" not in still


# ------------------------------------------------------------------ voice

@check
def tts_audio_becomes_48k_stereo_for_discord():
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(24_000)
        wf.writeframes(np.zeros(24_000, dtype="<i2").tobytes())
    pcm, sr = decode_wav(buf.getvalue())
    assert sr == 24_000 and pcm.size == 24_000
    out = to_discord(pcm, sr)
    assert len(out) == 48_000 * 2 * 2           # one second, 2 channels, 2 bytes


@check
def downsampling_carries_the_remainder_so_packets_dont_click():
    class St:
        residual = sinkmod.EMPTY
    st = St()
    total = 0
    for _ in range(7):                            # 7 packets of 20 ms, 960 frames stereo
        total += sinkmod.downsample(np.zeros(961 * 2, dtype="<i2").tobytes(), st).size
    assert total == (961 * 7) // 3 and st.residual.size == (961 * 7) % 3


@check
def dave_frames_are_opened_dropped_or_passed_through():
    class Sess:
        ready = True
        def __init__(self, passthrough):
            self.pt = passthrough
        def decrypt(self, uid, mt, data):
            if data.startswith(b"E"):
                return data[1:]
            raise ValueError("not encrypted")
        def can_passthrough(self, uid):
            return self.pt
    assert sinkmod.open_dave(Sess(False), 1, b"Eopus") == b"opus"
    assert sinkmod.open_dave(Sess(False), 1, b"plain") is None
    assert sinkmod.open_dave(Sess(True), 1, b"plain") == b"plain"
    assert sinkmod.open_dave(None, 1, b"plain") == b"plain"

    class Conn:
        dave_protocol_version = 0
        dave_session = Sess(False)
    class VC:
        _connection = Conn()
    assert sinkmod.dave_session(VC()) is None, "no protocol version means no E2EE on this call"



@check
def the_sink_counts_where_call_audio_stops():
    class Sess:
        ready, status, epoch = True, 1, 3
        def decrypt(self, uid, mt, data):
            raise ValueError("no key for this user")
        def can_passthrough(self, uid):
            return False
        def get_user_ids(self):
            return [1, 2]
    class Conn:
        dave_protocol_version = 1
        dave_session = Sess()
    class VC:
        _connection = Conn()
    class Data:
        def __init__(self, opus):
            self.opus = opus
    class User:
        bot = False
        def __init__(self, uid):
            self.id = uid
    cfg = Config()
    sink = sinkmod.CallSink(vc=VC(), ear=None, cfg=cfg, listen_to={7},
                            on_utterance=None, loop=asyncio.new_event_loop())
    sink.write(None, Data(b"x"))
    sink.write(User(8), Data(b"x"))
    sink.write(User(7), Data(sinkmod.OPUS_SILENCE))
    sink.write(User(7), Data(b"secret"))
    assert dict(sink.stats) == {"packets": 4, "no_user": 1, "not_listened": 1,
                                "silence": 1, "dave_dropped": 1}, dict(sink.stats)
    assert sink.report(100.0) and not sink.report(101.0) and not sink.report(200.0)
    assert sinkmod.describe_dave(VC()) == "protocol=1 ready=True status=1 epoch=3 users=2"
    Sess.ready = False                     # E2EE call, session not ready: still ciphertext
    sink.write(User(7), Data(b"secret"))
    assert sink.stats["dave_not_ready"] == 1, "encrypted frames must not reach the decoder"


@check
def a_join_sound_or_a_blip_doesnt_cut_her_off_but_real_speech_does():
    # Live call: she stopped ~0.15 s into every clip because any packet from the caller
    # counted as talking. Now it takes barge_in_ms of loud audio, outside join_grace_ms.
    class Segment:
        async def feed(self, pcm):
            pass
        async def flush(self):
            return ""
        async def close(self):
            pass

    def packet(level: float) -> bytes:                    # 20 ms of 48 kHz stereo s16
        tone = level * np.sin(np.arange(960) * 2 * np.pi * 440 / 48_000)
        return (np.repeat(tone, 2) * 32767).astype("<i2").tobytes()

    async def go():
        stops = []
        async def stopped(speaker):
            stops.append(speaker.name)
        sink = sinkmod.CallSink(vc=None, ear=None, cfg=Config(), listen_to={7},
                                on_utterance=None, on_speech_start=stopped,
                                loop=asyncio.get_running_loop())
        st = sinkmod._State(sinkmod.Speaker(7, "Shadow"), decoder=None, segment=Segment())
        clock = [100.0]

        async def talk(seconds: float, level: float):
            for _ in range(round(seconds / 0.02)):
                st.chunks.append(packet(level))
                clock[0] += 0.02
                await sink._service(st, clock[0])
            await asyncio.sleep(0)

        def pause():                                     # what write() does after a gap
            st.announced, st.voiced = False, 0.0

        sink.joined(7, now=clock[0])
        await talk(1.0, 0.5)                             # entrance sound right after joining
        assert stops == [], "a sound in the join grace cut her off"
        pause()
        clock[0] += 1.0
        await talk(0.15, 0.5)                            # a click or a cough
        assert stops == [], "0.15 s isn't someone talking"
        pause()
        await talk(1.0, 0.003)                           # fan hum, below the voiced level
        assert stops == [], "quiet hum counted as speech"
        pause()
        await talk(0.5, 0.3)                             # really talking
        assert stops == ["Shadow"], stops
        await talk(0.5, 0.3)
        assert stops == ["Shadow"], "one burst stops her once"

    asyncio.run(go())
    assert sinkmod.voiced_seconds(np.zeros(100, dtype=np.float32)) == 0.0
    keys = documented_settings()
    assert {"BARGE_IN_MS", "JOIN_GRACE_MS"} <= keys


@check
def davey_0_2_is_refused_because_its_session_never_becomes_ready():
    assert sinkmod.davey_problem("0.1.7") == ""
    assert "never becomes ready" in sinkmod.davey_problem("0.2.0")
    assert sinkmod.davey_problem(None)
    pin = next(ln for ln in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
               if ln.startswith("davey"))
    assert "<0.2" in pin, pin

@check
def voices_only_offer_what_is_configured_and_fall_back_to_the_default():
    v = Voices(Config(kokoro_url="http://k/v1", default_voice="amika"), {"kokoro": "af_bella"}, {})
    assert list(v.backends) == ["kokoro"] and v.default == "kokoro"
    backend, vid = v.pick("elevenlabs", None)
    assert backend.name == "kokoro" and vid == "af_bella"
    assert Voices(Config(), {}, {}).pick(None, None) == (None, "")


@check
def the_mouth_plays_in_order_and_barge_in_drops_the_queue():
    from kitten.voice.mouth import Mouth

    class SlowVoice:
        name = "fake"
        async def speak(self, text, vid):
            await asyncio.sleep(0.01 if text != "one" else 0.05)   # later ones finish first
            return np.full(240, len(text), dtype="<i2"), 24_000
        async def close(self): ...

    class VC:
        def __init__(self):
            self.played, self._playing = [], False
        def is_connected(self): return True
        def is_playing(self): return self._playing
        def stop(self): self._playing = False
        def play(self, source, after):
            self.played.append(np.frombuffer(source.read(), dtype="<i2")[0])
            loop = asyncio.get_running_loop()
            loop.call_later(0.01, after, None)

    async def go():
        m, vc = Mouth(SlowVoice()), VC()
        await m.attach(vc)
        for s in ("one", "three", "seven"):
            await m.say(s)
        await asyncio.sleep(0.2)
        assert vc.played == [3, 5, 5], vc.played           # by length of text, in the order said
        await m.say("never")
        m.stop()
        await asyncio.sleep(0.1)
        assert len(vc.played) == 3, "barge-in should have dropped 'never'"
        await m.close()
    asyncio.run(go())


# ---------------------------------------------------------------- surface

@check
def the_discord_surface_builds_without_connecting():
    from kitten.bot import Kitten
    from kitten.voice.ear import Ear
    cfg = Config(token="x", owner_id=1, brain_model="m", home_guild_id=2)
    async def go():
        bot = Kitten(cfg, heart(), Voices(cfg, {}, {}), Ear("http://e/v1", "m"))
        names = {c.name for c in bot.tree.get_commands()}
        assert names == {"call", "hangup", "play", "voice", "settings", "notes", "forget", "dress"}, names
        await bot.close()
    asyncio.run(go())



@check
def presence_on_with_the_portal_intents_off_starts_her_without_it_instead_of_offline():
    import discord
    from kitten.bot import Kitten, start_with_fallback
    from kitten.voice.ear import Ear
    started, members_too = [], []

    async def fake_start(self, token):
        if self.intents.presences or members_too:
            raise discord.PrivilegedIntentsRequired(None)
        started.append(self)

    async def go(cfg, portal=lambda token: None):
        bots: list = []
        Kitten.start, real = fake_start, Kitten.start
        try:
            await start_with_fallback(lambda: Kitten(cfg, heart(), Voices(cfg, {}, {}), Ear("http://e/v1", "m")),
                                      cfg, bots, check=portal)
        finally:
            Kitten.start = real
            for b in bots:
                await b.close()
        return bots

    cfg = Config(token="x", owner_id=1, brain_model="m", home_guild_id=2, presence=True)
    bots = asyncio.run(go(cfg))
    assert len(bots) == 2 and started == [bots[1]] and not bots[1].intents.presences
    assert not cfg.presence and cfg.presence_refused, "the doctor page should say why games are off"
    cfg = Config(token="x", owner_id=1, brain_model="m", home_guild_id=2, presence=True)
    bots = asyncio.run(go(cfg, portal=lambda token: False))
    assert len(bots) == 1 and not bots[0].intents.presences, "asked the portal first: no refused login"
    assert cfg.presence_refused
    import httpx
    from kitten.bot import portal_allows_presence

    def flags(n):
        return lambda url, **kw: httpx.Response(200, json={"flags": n})
    assert portal_allows_presence("t", get=flags((1 << 13) | (1 << 15))) is True
    assert portal_allows_presence("t", get=flags(1 << 13)) is False, "members intent off"
    assert portal_allows_presence("t", get=lambda url, **kw: httpx.Response(401)) is None
    members_too.append(True)                       # refused for another reason: presence was never on
    try:
        asyncio.run(go(Config(token="x", owner_id=1, brain_model="m", home_guild_id=2, presence=False)))
    except discord.PrivilegedIntentsRequired:
        pass
    else:
        raise AssertionError("with presence already off, the error is real and must surface")


# ------------------------------------------------------------- voice notes

def _ogg_pages(data: bytes):
    import struct
    from kitten.voice.note import ogg_crc
    i = 0
    while i < len(data):
        assert data[i:i + 4] == b"OggS", f"no capture pattern at {i}"
        flags, granule, _serial, seq, crc, nseg = struct.unpack_from("<BqIIIB", data, i + 5)
        lacing = data[i + 27:i + 27 + nseg]
        end = i + 27 + nseg + sum(lacing)
        page = bytearray(data[i:end])
        page[22:26] = b"\0\0\0\0"
        assert ogg_crc(bytes(page)) == crc, f"bad CRC on page {seq}"
        packets, cur, body = [], b"", data[i + 27 + nseg:end]
        for n in lacing:
            cur, body = cur + body[:n], body[n:]
            if n < 255:
                packets.append(cur)
                cur = b""
        yield flags, granule, seq, packets
        i = end


@check
def a_voice_note_is_an_ogg_opus_file_that_decodes_to_the_same_length():
    import struct
    from discord.opus import Decoder
    from kitten.voice import note
    t = np.arange(int(2.3 * 24_000)) / 24_000
    pcm = (np.sin(2 * np.pi * 330 * t) * 9000).astype("<i2")
    vn = note.make(pcm, 24_000)
    pages = list(_ogg_pages(vn.ogg))
    assert pages[0][0] & 2 and pages[-1][0] & 4, "first page BOS, last page EOS"
    assert [p[2] for p in pages] == list(range(len(pages))), "page numbers run in order"
    head = pages[0][3][0]
    assert head[:8] == b"OpusHead" and struct.unpack_from("<BBHI", head, 8) == (1, 2, note.PRE_SKIP, 48_000)
    assert pages[1][3][0].startswith(b"OpusTags")
    from kitten.voice.tts import to_discord
    samples = len(to_discord(pcm, 24_000)) // 4
    assert pages[-1][1] == note.PRE_SKIP + samples, "last granule = pre-skip + real length"
    dec, decoded = Decoder(), 0
    for _f, _g, _s, packets in pages[2:]:
        for pkt in packets:
            decoded += len(dec.decode(pkt, fec=False)) // 4
    assert decoded == -(-samples // 960) * 960, (decoded, samples)
    assert abs(vn.seconds - samples / 48_000) < 1e-6 and 0 < len(vn.waveform) <= 256


@check
def a_voice_note_waveform_follows_loudness():
    from kitten.voice import note
    quiet_then_loud = np.repeat(np.concatenate([np.full(4800, 300), np.full(4800, 30000)]), 2)
    w = note.waveform(quiet_then_loud.astype("<i2").tobytes(), points=4)
    assert len(w) == 4 and w[0] < 10 and w[-1] > 200, list(w)


@check
def a_voice_note_uploads_flagged_as_a_voice_message_with_no_text():
    import base64
    import json
    from kitten.voice.note import VoiceNote, upload_form
    form = upload_form(VoiceNote(b"OggS...", 3.14159, bytes([0, 128, 255])))
    payload = json.loads(form[0]["value"])
    assert payload["flags"] == 1 << 13 and "content" not in payload
    att = payload["attachments"][0]
    assert att["duration_secs"] == 3.14 and base64.b64decode(att["waveform"]) == bytes([0, 128, 255])
    assert form[1]["name"] == "files[0]" and form[1]["content_type"] == "audio/ogg"
    assert form[1]["filename"] == att["filename"] == "voice-message.ogg"


@check
def voice_notes_are_off_unless_they_pick_sometimes_or_always():
    import random
    from kitten.voice.note import wants_note
    m = Memory(":memory:")
    p = m.person(1, "sam")
    assert p.voice_notes == 0 and not any(wants_note(p) for _ in range(50))
    m.set(1, voice_notes=2)
    assert all(wants_note(m.person(1)) for _ in range(20))
    m.set(1, voice_notes=1)
    rng = random.Random(4)
    hits = sum(wants_note(m.person(1), rng) for _ in range(400))
    assert 80 < hits < 160, hits


@check
def an_old_kitten_db_gains_voice_notes_without_losing_anyone():
    import sqlite3
    import tempfile
    path = Path(tempfile.mkdtemp(prefix="kitten-db-")) / "kitten.db"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE people (user_id INTEGER PRIMARY KEY, name TEXT NOT NULL, dress INTEGER,"
                " voice TEXT, voice_id TEXT, nudges INTEGER NOT NULL DEFAULT 0,"
                " calls INTEGER NOT NULL DEFAULT 0, quiet_from INTEGER NOT NULL DEFAULT 23,"
                " quiet_to INTEGER NOT NULL DEFAULT 9, tz_offset INTEGER NOT NULL DEFAULT 0,"
                " last_seen REAL NOT NULL DEFAULT 0, last_nudge REAL NOT NULL DEFAULT 0, dm_channel INTEGER)")
    old.execute("INSERT INTO people(user_id, name, nudges) VALUES (7, 'sam', 1)")
    old.commit()
    old.close()
    m = Memory(path)
    p = m.person(7)
    assert p.name == "sam" and p.nudges and p.voice_notes == 0
    m.set(7, voice_notes=1)
    assert Memory(path).person(7).voice_notes == 1


@check
def a_voice_note_reply_is_written_to_be_spoken_not_as_a_call():
    h = heart()
    p = h.meet(1, "sam")
    d = h.dress_for(p)
    sys = render.system(d, p, [], place="dm", medium=render.NOTE)
    assert "voice message" in sys and "voice call" not in sys
    assert d.text_style in sys and d.voice_style not in sys, "v1's voice_style says 'on a voice call'"


@check
def a_failed_voice_note_falls_back_to_text_and_a_good_one_posts_a_voice_message():
    from kitten.bot import Kitten
    from kitten.voice.ear import Ear
    cfg = Config(token="x", owner_id=1, brain_model="m", home_guild_id=2)

    class Voice:
        name = "fake"
        def __init__(self, ok):
            self.ok = ok
        async def speak(self, text, vid):
            if not self.ok:
                raise RuntimeError("tts down")
            return np.full(4800, 1000, dtype="<i2"), 24_000

    class Voices:
        def __init__(self, ok):
            self.v = Voice(ok)
            self.backends = {"fake": self.v}
        def pick(self, backend, vid):
            return self.v, ""

    class Typing:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False

    class Channel:
        id = 55
        def typing(self):
            return Typing()

    async def go():
        bot = Kitten(cfg, heart(), Voices(True), Ear("http://e/v1", "m"))
        sent = []
        async def request(route, **kw):
            sent.append((route.path, kw["form"]))
        bot.http.request = request
        person = bot.heart.meet(1, "sam")
        assert await bot.send_note(Channel(), person, "hiii **you** :3")
        assert sent and sent[0][0] == "/channels/{channel_id}/messages"
        assert not await bot.send_note(Channel(), person, "*purrs*"), "nothing to say out loud"
        bot.voices = Voices(False)
        assert not await bot.send_note(Channel(), person, "hiii"), "tts failure means text instead"
        assert len(sent) == 1
        await bot.close()
    asyncio.run(go())

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64


@check
def a_picture_reaches_the_brain_but_memory_keeps_only_a_mark():
    async def go():
        h = heart("omg ur base is so cute", "- a minecraft base with a moat", "the one with the moat?")
        p = h.meet(1, "sam")
        await h.say_once(p, 10, "look at my base", pictures=[("image/png", PNG)])
        parts = h.brain.asked[0][-1]["content"]
        assert parts[0] == {"type": "text", "text": "look at my base"}, parts
        assert parts[1]["image_url"]["url"].startswith("data:image/png;base64,iVBORw0KGgo"), parts[1]
        kept = h.memory.recent(10)[0]["text"]
        assert kept == "look at my base [sent a picture]", kept
        await asyncio.gather(*h._noting)
        assert [r["text"] for r in h.memory.lately(1)] == ["a minecraft base with a moat"], "she remembers what she saw"
        await h.say_once(p, 10, "which one did u like")
        last = h.brain.asked[-1]
        assert all(isinstance(m["content"], str) for m in last[1:]), "old pictures aren't resent"
        assert "they showed you: a minecraft base with a moat" in last[0]["content"]
        await h.say_once(p, 11, "", pictures=[("image/png", PNG)] * 2)
        assert h.brain.asked[-1][-1]["content"][0]["text"] == "[sent 2 pictures]"
    asyncio.run(go())


@check
def claude_gets_pictures_as_base64_image_blocks():
    _, msgs = for_claude([{"role": "user", "content": render.with_pictures("hi", [("image/png", PNG)])}])
    text, image = msgs[0]["content"]
    assert text == {"type": "text", "text": "hi"}
    assert image["type"] == "image" and image["source"]["media_type"] == "image/png", image
    import base64
    assert base64.b64decode(image["source"]["data"]) == PNG


@check
def a_brain_that_cant_see_still_gets_the_words():
    from kitten.brain import BrainError

    class Blind(ScriptedBrain):
        async def stream(self, messages, **kw):
            if not isinstance(messages[-1]["content"], str):
                self.asked.append(messages)
                raise BrainError("400: this model does not support images")
            async for piece in super().stream(messages, **kw):
                yield piece

    async def go():
        h = Heart(Blind("cant see it but i bet its cute"), Memory(":memory:"), Wardrobe(ROOT / "dress"))
        p = h.meet(1, "sam")
        assert await h.say_once(p, 10, "look", pictures=[("image/png", PNG)]) == "cant see it but i bet its cute"
        assert h.brain.asked[-1][-1]["content"] == "look [sent a picture you can't see]"
    asyncio.run(go())


@check
def pictures_are_picked_typed_by_their_bytes_and_shrunk_through_the_proxy():
    from kitten.bot import Kitten, pictures_in
    from kitten.voice.ear import Ear

    class Att:
        def __init__(self, kind, data=PNG, w=800, h=600, name="a.png"):
            self.content_type, self.data, self.width, self.height, self.filename = kind, data, w, h, name
            self.proxy_url = "https://media.discordapp.net/attachments/1/2/a.png?ex=1&hm=2"
        async def read(self):
            return self.data

    class Msg:
        def __init__(self, *atts):
            self.attachments = list(atts)

    assert [a.content_type for a in pictures_in(Msg(Att("image/png"), Att("application/pdf"),
                                                    Att("image/jpeg; charset=x")))] == ["image/png", "image/jpeg; charset=x"]
    assert render.picture_url("https://m/x.png", 800, 600) is None, "small enough as it is"
    assert render.picture_url("https://m/x.png?ex=1", 3840, 2160) == "https://m/x.png?ex=1&width=1568&height=882"
    assert render.picture_type(b"\xff\xd8\xff\xe0rest") == "image/jpeg"
    assert render.picture_type(b"RIFF\0\0\0\0WEBPVP8 ") == "image/webp"
    assert render.picture_type(b"<html>") is None

    async def go():
        cfg = Config(token="x", owner_id=1, brain_model="m", home_guild_id=2)
        bot = Kitten(cfg, heart(), Voices(cfg, {}, {}), Ear("http://e/v1", "m"))
        fetched = []
        async def cdn(url):
            fetched.append(url)
            return b"\xff\xd8\xff" + b"\0" * 32       # the proxy may hand back another type
        bot.http.get_from_cdn = cdn
        big = Att("image/png", w=4000, h=3000)
        seen, unseen = await bot.look([Msg(Att("image/png"), big, Att("image/png", data=b"<html>"))])
        assert [k for k, _ in seen] == ["image/png", "image/jpeg"] and unseen == 1, (seen, unseen)
        assert fetched and "width=1568&height=1176" in fetched[0], fetched
        seen, unseen = await bot.look([Msg(*[Att("image/png")] * 6)])
        assert len(seen) == render.MAX_PICTURES and unseen == 2
        bot.cfg.see_pictures = False
        assert await bot.look([Msg(Att("image/png"))]) == ([], 1)
        await bot.close()
    asyncio.run(go())
    assert "SEE_PICTURES" in documented_settings()


@check
def she_can_answer_with_just_a_reaction_and_replies_to_a_message_she_answers_late():
    import discord
    from kitten.bot import Kitten
    from kitten.voice.ear import Ear

    assert render.reaction("[react: 😂]") == ("😂", "")
    assert render.reaction("[React:<:cat:12>] omg same") == ("<:cat:12>", "omg same")
    assert render.reaction("i said [react: x] lol") == (None, "i said [react: x] lol")
    assert render.speakable("[react: 😂] haha") == "haha"
    p = heart().meet(1, "sam")
    d = heart().dress_for(p)
    assert render.REACT_HOW in render.system(d, p, [], place="dm", medium=render.TEXT)
    assert render.REACT_HOW not in render.system(d, p, [], place="dm", medium=render.VOICE)

    class Typing:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False

    class DM(discord.DMChannel):           # isinstance checks in the bot
        def __init__(self):
            self.id, self.sent = 55, []
        def typing(self):
            return Typing()
        async def send(self, text, **kw):
            self.sent.append((text, kw.get("reference") or None))

    class Author:
        id, bot, name, display_name = 1, False, "sam", "sam"

    class Msg:
        def __init__(self, mid, text, channel):
            self.id, self.content, self.channel, self.author = mid, text, channel, Author()
            self.attachments, self.mentions, self.reference, self.reactions = [], [], None, []
        async def add_reaction(self, emoji):
            if emoji == "notanemoji":
                raise discord.HTTPException(type("R", (), {"status": 400, "reason": "x"})(), "Unknown Emoji")
            self.reactions.append(emoji)

    async def go():
        cfg = Config(token="x", owner_id=1, brain_model="m", home_guild_id=2)
        bot = Kitten(cfg, heart("[react: 😂]", "[react: 🐱] cute\nso cute", "ok ok", "[react: notanemoji]"),
                     Voices(cfg, {}, {}), Ear("http://e/v1", "m"))
        bot._connection.user = type("Me", (), {"id": 99, "mentioned_in": lambda *a: False})()
        dm = DM()
        m1 = Msg(1, "lmao", dm)
        bot._last_in[dm.id] = 1
        await bot._answer([m1])
        assert m1.reactions == ["😂"] and dm.sent == [], (m1.reactions, dm.sent)
        m2 = Msg(2, "look at my cat", dm)
        bot._last_in[dm.id] = 2
        await bot._answer([m2])
        assert m2.reactions == ["🐱"] and dm.sent == [("cute", None), ("so cute", None)], dm.sent
        m3 = Msg(3, "wait", dm)
        bot._last_in[dm.id] = 4                 # her answer to something else landed after it
        await bot._answer([m3])
        assert dm.sent[-1] == ("ok ok", m3), "a late answer points at the message it answers"
        m5 = Msg(5, "hm", dm)
        bot._last_in[dm.id] = 5
        await bot._answer([m5])
        assert dm.sent[-1] == ("notanemoji", None), "a reaction Discord refuses is said instead"
        await bot.close()
    asyncio.run(go())


@check
def her_mood_holds_for_the_day_bends_after_a_game_and_reaches_her_prompt_before_the_boundaries():
    import random
    m = Memory(":memory:")
    morning = time.mktime((2026, 12, 16, 9, 0, 0, 0, 0, -1))
    mood = Mood(m, random.Random(3))
    day = mood.today(morning)
    assert day in ("cozy", "hyper", "sleepy", "dreamy")
    assert all(Mood(m, random.Random(s)).today(morning + 3600 * 8) == day for s in range(20)), \
        "picked once a day, kept across restarts"
    assert mood.now(now=morning) == (day, "")
    mood.after_rps("win", now=morning)                     # they won, so she lost
    assert mood.now(now=morning + 60) == ("sulky", "lost_rps")
    assert mood.now(now=morning + 4 * 3600)[0] == day, "a game only colours a few hours"
    p = m.person(1, "sam")
    m.set(1, last_seen=morning - 2 * 86_400)
    assert mood.now([m.person(1)], now=morning + 5 * 3600) == ("lonely", "alone")

    async def go():
        h = heart("hmph", "[react: 😤] ok")
        p = h.meet(1, "sam")
        h.mood.feel("smug", "won_rps")
        await h.say_once(p, 10, "gg")
        sys = h.brain.asked[0][0]["content"]
        assert render.MOOD_WHY["won_rps"] in sys and sys.index("## Your mood") < sys.index("## Boundaries")
        assert sys.rstrip().endswith(h.dress_for(p).boundaries)
        assert await h.opener(p) == "ok", "a message she starts never carries a reaction tag"
        assert render.REACT_HOW not in h.brain.asked[1][0]["content"]
    asyncio.run(go())


@check
def an_old_notes_table_gains_kinds_and_keeps_its_facts():
    import sqlite3
    import tempfile
    path = Path(tempfile.mkdtemp(prefix="kitten-db-")) / "kitten.db"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,"
                " text TEXT NOT NULL, at REAL NOT NULL, hits INTEGER NOT NULL DEFAULT 0)")
    old.execute("INSERT INTO notes(user_id, text, at) VALUES (7, 'has a cat named Bean', ?)", (time.time(),))
    old.commit()
    old.close()
    m = Memory(path)
    assert m.notes(7) == ["has a cat named Bean"]
    assert m.note(7, "a photo of Bean", kind="saw") and m.remembered(7)["saw"][0]["text"] == "a photo of Bean"
    assert not m.note(7, "has a cat named Bean"), "reinforced, not doubled"


@check
def a_talk_that_ends_becomes_a_diary_line_and_a_dated_plan_gets_asked_about_the_day_after():
    from kitten.idle import follow_up, talk_over
    now = time.time()
    friday = render.local_day(type("P", (), {"tz_offset": 0})(), now + 2 * 86_400)
    h = heart("good luck!!", "u got this", "byeee", f"- likes ramen\n- [{friday}] math exam",
              "they were nervous about a math exam on friday; you cheered them on",
              "sooo how did the math exam go??")
    p = h.meet(1, "sam")
    h.memory.set(1, nudges=1, quiet_from=0, quiet_to=0)

    async def go():
        await h.say_once(p, 10, "i have a math exam friday")
        await h.say_once(p, 10, "so nervous")
        await h.say_once(p, 10, "ok bye")
        assert not talk_over(h.memory.person(1), h.memory, on_call=False, now=now), "still talking"
        later = now + 3 * 3600
        assert talk_over(h.memory.person(1), h.memory, on_call=False, now=later)
        assert not talk_over(h.memory.person(1), h.memory, on_call=True, now=later), "never mid-call"
        line = await h.wrap_up(h.memory.person(1))
        assert line and "math exam" in line, line
        assert not talk_over(h.memory.person(1), h.memory, on_call=False, now=later), "written up once"
        kinds = {k: [r["text"] for r in rows] for k, rows in h.memory.remembered(1).items()}
        assert kinds["fact"] == ["likes ramen"] and "math exam" in kinds["episode"], kinds
        sys = render.system(h.dress_for(p), h.memory.person(1), [], place="dm", medium=render.TEXT,
                            coming=h.memory.coming_up(1, render.local_day(p, now)), now=now)
        assert "## Coming up for sam" in sys and ": math exam" in sys

        cfg = Config()
        person = h.memory.person(1)
        assert follow_up(cfg, person, h.memory, now=now + 86_400) is None, "not before it happens"
        assert follow_up(cfg, person, h.memory, now=now + 2 * 86_400) is None, "not on the day itself"
        due = follow_up(cfg, person, h.memory, now=now + 3 * 86_400)
        assert due and due["text"] == "math exam", due
        h.memory.set(1, nudges=0)
        assert follow_up(cfg, h.memory.person(1), h.memory, now=now + 3 * 86_400) is None, "nudge rules hold"
        h.memory.set(1, nudges=1)
        assert follow_up(cfg, h.memory.person(1), h.memory, now=now + 9 * 86_400) is None, "too late to ask"
        text = await h.opener(h.memory.person(1), follow_up=due)
        assert text == "sooo how did the math exam go??"
        assert "math exam was on" in h.brain.asked[-1][-1]["content"]
        h.memory.followed_up(due["id"])
        assert follow_up(cfg, h.memory.person(1), h.memory, now=now + 3 * 86_400) is None, "asked once"
        page = render.notes_page(h.memory.remembered(1))
        assert "**what i know**" in page and "**what happened**" in page and "math exam" in page, page
    asyncio.run(go())


@check
def check_flags_a_whisper_model_speaches_never_downloaded():
    from kitten.voice.ear import model_problem

    class Reply:
        def __init__(self, ids):
            self.ids = ids

        def raise_for_status(self):
            pass

        def json(self):
            return {"data": [{"id": i} for i in self.ids]}

    def server(*ids):
        return lambda url, **kw: Reply(ids)

    def down(url, **kw):
        raise ConnectionError("refused")

    url, model = "http://127.0.0.1:8000/v1", "Systran/faster-whisper-small"
    assert model_problem(url, model, get=server(model)) == ""
    missing = model_problem(url, model, get=server("whisper-1"))
    assert model in missing and f"POST {url}/models/{model}" in missing
    assert "can't reach" in model_problem(url, model, get=down)


@check
def call_rooms_get_a_safe_readable_name():
    from kitten.voice.call import room_name
    assert room_name("Susu", "xX Sam!! Xx") == "📞 susu-xx-sam-xx"
    assert room_name("Susu", "🌸🌸") == "📞 susu-you"


@check
def tuning_from_config_sets_her_prompt_size_and_reply_limits():
    import os
    from kitten.config import Tuning

    class Recording(ScriptedBrain):
        def __init__(self):
            super().__init__()
            self.kw: list[dict] = []

        async def stream(self, messages, **kw):
            self.kw.append(kw)
            async for piece in super().stream(messages):
                yield piece

    keys = {"HISTORY_TURNS": "3", "REPLY_MAX_TOKENS": "640", "SPOKEN_MAX_TOKENS": "210", "TEMPERATURE": "0.5"}
    old = {k: os.environ.get(k) for k in keys}
    os.environ.update(keys)
    try:
        t = Tuning.from_env()
    finally:
        for k, v in old.items():
            os.environ.pop(k) if v is None else os.environ.__setitem__(k, v)
    assert (t.history_turns, t.reply_max_tokens, t.temperature) == (3, 640, 0.5)
    assert Tuning().history_turns == 24 and Tuning().reply_max_tokens == 300   # old behaviour by default

    brain = Recording()
    h = Heart(brain, Memory(":memory:"), Wardrobe(ROOT / "dress"), t)
    p = h.meet(1, "sam")

    async def go():
        for i in range(5):
            await h.say_once(p, 10, f"msg {i}")
        await h.say_once(p, 10, "say it", medium=render.VOICE)
    asyncio.run(go())
    assert brain.kw[0]["max_tokens"] == 640 and brain.kw[0]["temperature"] == 0.5
    assert brain.kw[-1]["max_tokens"] == 210                                  # spoken reply
    history = [m for m in brain.asked[-1] if m["role"] != "system"][:-1]
    assert len(history) == 3, len(history)                                    # only the last 3 turns


@check
def config_toml_fills_settings_but_env_wins_and_secrets_never_come_from_it():
    import tempfile
    from kitten.config import CONFIG_FILE, apply_config_file, config_file_values
    p = Path(tempfile.mkdtemp(prefix="kitten-cfg-")) / "CONFIG.toml"
    p.write_text('[voices]\ndefault_voice = "amika"\nkokoro_url = "http://k/v1"\namika_url = "http://a"\n'
                 '[presence]\npresence = true\n[calls]\nendpoint_ms = 300\n'
                 '[oops]\ndiscord_token = "nope"\n', encoding="utf-8")
    env = {"KOKORO_URL": "http://mine/v1", "AMIKA_URL": ""}
    filled = apply_config_file(p, env)
    assert env["KOKORO_URL"] == "http://mine/v1"               # .env wins
    assert env["AMIKA_URL"] == "http://a"                       # a blank .env line doesn't hide CONFIG.toml
    assert env["DEFAULT_VOICE"] == "amika" and env["PRESENCE"] == "true" and env["ENDPOINT_MS"] == "300"
    assert "DISCORD_TOKEN" not in env and "KOKORO_URL" not in filled
    shipped = config_file_values(CONFIG_FILE)                    # the real one parses, holds no secrets
    assert "DEFAULT_VOICE" in shipped and not ({"DISCORD_TOKEN", "ANTHROPIC_KEY", "OWNER_ID"} & set(shipped))
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "DEFAULT_VOICE" not in example and "DISCORD_TOKEN" in example


@check
def local_paths_come_from_env_with_repo_defaults_and_the_voice_server_gets_them():
    import tempfile
    from kitten.start import resolve_paths, voice_server_cmd
    root = Path(tempfile.gettempdir()) / "susu-root"
    p = resolve_paths({}, root)
    assert p["VOICE_ENGINE_DIR"] is None                       # asked for, never guessed
    assert p["SPEAKERS_DIR"] == root / ".weights/speakers"
    assert p["VOICES_DIR"] == root / ".voices"
    engine = Path(tempfile.gettempdir()) / "tts-engine"
    p = resolve_paths({"VOICE_ENGINE_DIR": str(engine), "SPEAKERS_DIR": "my/speakers"}, root)
    assert p["VOICE_ENGINE_DIR"] == engine and p["SPEAKERS_DIR"] == root / "my/speakers"
    cmd = voice_server_cmd(engine, p["SPEAKERS_DIR"], 8002)
    assert cmd[1:] == ["main.py", "--port", "8002", "--host", "127.0.0.1",
                       "--speakers-dir", str(root / "my/speakers")], cmd
    assert "--character" in voice_server_cmd(engine, root, 8002, "Ireil")
    keys = documented_settings()
    assert {"VOICE_ENGINE_DIR", "SPEAKERS_DIR", "WEIGHTS_DIR", "VOICES_DIR"} <= keys


def _speakers_dir() -> tuple[Path, Path]:
    import json
    import tempfile
    root = Path(tempfile.mkdtemp(prefix="kitten-speakers-"))
    base = root / "base"
    base.mkdir()
    for name in ("s1v3.ckpt", "s2Gv2ProPlus.pth"):
        (base / name).write_bytes(b"w")

    def speaker(sid, char, refs):
        (root / "speakers" / sid / "references").mkdir(parents=True)
        (root / "speakers" / sid / "character.json").write_text(json.dumps(char), encoding="utf-8")
        (root / "speakers" / sid / "references" / "emotions.json").write_text(
            json.dumps(refs), encoding="utf-8")
        return root / "speakers" / sid

    speaker("Ireil", {"character_id": "Ireil", "llm_model": "../../base/s1v3.ckpt",
                      "vocoder_model": "../../base/s2Gv2ProPlus.pth", "language": "English"},
            {"_note": "x", "neutral1": {"audio": "e3_01.wav", "text": "the stars hum"}})
    yj = speaker("YJ", {"character_id": "YJ", "language": "English"},       # zero-shot, no weights named
                 {"happy1": {"audio": "yj.wav", "text": "hi"}})
    sakura = speaker("Sakura", {"llm_model": "Sakura.ckpt", "vocoder_model": "Sakura.pth",
                                "language": "Chinese"},
                     {"neutral1": {"audio": "n.wav", "text": "ni hao"}, "sad1": {"audio": "s.wav", "text": "..."}})
    (sakura / "Sakura.ckpt").write_bytes(b"w")
    (sakura / "Sakura.pth").write_bytes(b"w")
    assert yj.is_dir()
    return root / "speakers", base


@check
def a_speaker_folder_gives_sovits_its_clip_transcript_language_and_weights():
    from kitten.voice import speakers
    sp, base = _speakers_dir()
    assert speakers.ids(sp) == ["Ireil", "Sakura", "YJ"]
    ireil = speakers.load(sp, "Ireil", base)
    assert ireil.ref_audio == (sp / "Ireil" / "references" / "e3_01.wav").resolve()
    assert ireil.ref_audio.is_absolute() and ireil.prompt_text == "the stars hum"
    assert ireil.prompt_lang == "en" and ireil.gpt_weights == (base / "s1v3.ckpt").resolve()
    yj = speakers.load(sp, "YJ", base)                       # no neutral1: first clip; no weights: base
    assert yj.prompt_text == "hi" and yj.sovits_weights == (base / "s2Gv2ProPlus.pth").resolve()
    sakura = speakers.load(sp, "Sakura", base)
    assert sakura.prompt_lang == "zh" and sakura.gpt_weights == (sp / "Sakura" / "Sakura.ckpt").resolve()
    try:
        speakers.load(sp, "Amika", base)
        raise AssertionError("a missing speaker loaded")
    except speakers.SpeakerError as err:
        assert "Ireil" in str(err), "the error lists who is there"


@check
def sovits_swaps_weights_only_when_the_speaker_changes():
    import httpx
    from kitten.voice.tts import Sovits, VoiceError
    sp, base = _speakers_dir()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(32000)
        wf.writeframes(b"\0\0" * 320)
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/tts":
            calls.append(("tts", json.loads(req.content)))
            return httpx.Response(200, content=buf.getvalue())
        calls.append((req.url.path, req.url.params["weights_path"]))
        return httpx.Response(200, json="success")

    async def go():
        s = Sovits("http://sovits", {"text_lang": "en"}, sp, base)
        s.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        await s.speak("hello", "Ireil")
        await s.speak("again", "Ireil")
        await s.speak("hello", "YJ")                            # same base weights: no swap
        await s.speak("hi", "Sakura")
        try:
            await s.speak("hi", "Nobody")
            raise AssertionError("an unknown voice spoke")
        except VoiceError:
            pass
        await s.close()

    asyncio.run(go())
    kinds = [c[0] for c in calls]
    assert kinds == ["/set_gpt_weights", "/set_sovits_weights", "tts", "tts", "tts",
                     "/set_gpt_weights", "/set_sovits_weights", "tts"], kinds
    assert calls[5][1].endswith("Sakura.ckpt")
    body = calls[2][1]
    assert body["ref_audio_path"].endswith("e3_01.wav") and Path(body["ref_audio_path"]).is_absolute()
    assert body["text_lang"] == "en" and calls[7][1]["prompt_lang"] == "zh"


@check
def voice_ids_are_suggested_from_the_speaker_folders_so_sakura_shows_up():
    sp, _ = _speakers_dir()
    cfg = Config(sovits_url="http://sovits", amika_url="http://amika", kokoro_url="http://k",
                 speakers_dir=sp)
    v = Voices(cfg, {"kokoro": "af_bella+af_sky", "amika": "MekaHime_Amika"}, {})
    assert v.suggest("sovits") == ["Ireil", "Sakura", "YJ"]
    assert v.suggest("amika", "sak") == ["Sakura"]
    assert v.suggest("amika")[0] == "MekaHime_Amika", "her default comes first"
    assert "af_bella+af_sky" in v.suggest("kokoro") and v.suggest("kokoro", "jf") == ["jf_alpha",
                                                                                      "af_bella+jf_alpha"]
    assert v.suggest("elevenlabs") == [] and v.suggest(None) == []


@check
def check_makes_every_voice_really_speak_and_names_the_one_that_cant():
    from kitten.voice.tts import VoiceError
    sp, _ = _speakers_dir()
    v = Voices(Config(sovits_url="http://s", kokoro_url="http://k", amika_url="http://a",
                      elevenlabs_key="x", speakers_dir=sp), {"kokoro": "af_bella"}, {})
    asked = {}

    class Fine:
        async def speak(self, text, voice_id):
            asked["kokoro"] = voice_id
            return np.ones(24000, dtype=np.int16), 24000

    class Broken:
        async def speak(self, text, voice_id):
            asked["sovits"] = voice_id
            raise VoiceError("sovits 400: No module named 'resampy'")

    class Silent:
        async def speak(self, text, voice_id):
            return np.zeros(0, dtype=np.int16), 32000

    class Paid:
        async def speak(self, text, voice_id):
            raise AssertionError("--check spent ElevenLabs credits")

    v.backends = {"kokoro": Fine(), "sovits": Broken(), "amika": Silent(), "elevenlabs": Paid()}
    rows = {name: (ok, note) for name, ok, note in asyncio.run(v.smoke(render.VOICE_CHECK_LINE))}
    assert rows["voice kokoro"] == (True, "af_bella: 1.0s of audio")
    assert rows["voice sovits"][0] is False and "resampy" in rows["voice sovits"][1]
    assert asked["sovits"] == "Ireil", "no default: tries the first speaker folder"
    assert rows["voice amika"][0] is False, "no audio is a failure too"
    assert rows["voice elevenlabs"][0] is True
    every = asyncio.run(v.smoke(render.VOICE_CHECK_LINE, every_voice=True))
    sovits_rows = [note.split(":")[0] for name, _, note in every if name == "voice sovits"]
    assert sovits_rows == ["Ireil", "Sakura", "YJ"], "--all-voices tries every speaker folder"


@check
def gpt_sovits_installs_pinned_and_starts_from_its_own_folder():
    import contextlib
    import tempfile
    from kitten import setup_sovits
    from kitten.start import resolve_paths, sovits_server_cmd
    engine = Path(tempfile.mkdtemp(prefix="kitten-engine-"))
    cmd = sovits_server_cmd(engine, 9880)
    assert cmd[1].endswith("sovits_launch.py") and cmd[2:5] == ["-a", "127.0.0.1", "-p"]
    assert ".venv" in cmd[0]
    assert resolve_paths({}, engine)["SOVITS_ENGINE_DIR"] == engine / ".weights/engine"
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert setup_sovits.main(["--dry-run", "--dir", str(engine / "gsv")]) == 0
    text = out.getvalue()
    assert setup_sovits.COMMIT in text and "github.com/RVC-Boss/GPT-SoVITS" in text
    assert "resampy==0.4.3" in text, "upstream forgets resampy; /tts 400'd without it on the PC"
    assert "lid.176.bin" in setup_sovits.FETCH_MODELS, "zh prompts (Amika, Sakura) need fast_langdetect"
    assert "mekahime" not in text.lower() and "amika" not in text.lower(), "ships without Amika"
    keys = documented_settings()
    assert {"SOVITS_URL", "SOVITS_ENGINE_DIR"} <= keys


@check
def sovits_reads_reference_clips_without_torchcodec():
    import importlib.util
    import types
    spec = importlib.util.spec_from_file_location("sovits_launch", ROOT / "kitten/voice/sovits_launch.py")
    launch = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launch)
    src = launch.__loader__.get_source("sovits_launch")
    assert "import kitten" not in src and "from kitten" not in src, "runs in the engine's venv"
    clip = np.array([[0.0, 0.5], [0.25, -0.5], [0.5, 0.0]], dtype=np.float32)   # frames x channels
    sf = types.SimpleNamespace(read=lambda uri, start, frames, dtype, always_2d: (clip, 32000))
    torch = types.SimpleNamespace(from_numpy=lambda a: a)
    wav, sr = launch.soundfile_load(sf, torch)("ref.wav")
    assert sr == 32000 and wav.shape == (2, 3), "torchaudio shape is channels x frames"
    assert wav[0].tolist() == [0.0, 0.25, 0.5]
    fakes = {"torchaudio": types.ModuleType("torchaudio"), "soundfile": sf, "torch": torch}
    saved = {k: sys.modules.get(k) for k in [*fakes, "torchcodec"]}
    try:
        sys.modules.update(fakes)
        sys.modules["torchcodec"] = None                    # import fails, like on the PC
        assert launch.patch_torchaudio() and callable(sys.modules["torchaudio"].load)
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v


@check
def two_gpt_sovits_installs_cant_run_at_once_and_a_locked_file_gets_a_retry():
    import os
    import tempfile
    from kitten import setup_sovits
    tmp = Path(tempfile.mkdtemp(prefix="kitten-lock-"))
    lock = tmp / ".engine.setup.lock"
    assert setup_sovits.take_lock(lock)
    assert not setup_sovits.take_lock(lock), "a second install got in (WinError 32 on the PC)"
    old = setup_sovits.time.time() - setup_sovits.STALE_LOCK_S - 60
    os.utime(lock, (old, old))
    assert setup_sovits.take_lock(lock), "a crashed run's lock should expire"
    flag = tmp / "tried-once"
    flaky = [sys.executable, "-c",
             f"import pathlib,sys; p=pathlib.Path(r'{flag}'); sys.exit(0 if p.exists() else p.touch() or 1)"]
    assert setup_sovits.run(flaky, None, retries=1, wait=0)
    assert not setup_sovits.run([sys.executable, "-c", "raise SystemExit(1)"], None, retries=1, wait=0)


def _doctor_bot(**cfg_over):
    import types
    sp, _ = _speakers_dir()
    cfg = Config(token="SECRET-DISCORD-TOKEN", anthropic_key="SECRET-ANTHROPIC-KEY", brain="anthropic",
                 owner_id=1, allowed={2}, kokoro_url="http://127.0.0.1:8880/v1",
                 sovits_url="http://127.0.0.1:9880", amika_url="", speakers_dir=sp, **cfg_over)
    m = Memory(":memory:")
    m.person(1, "Shadow")
    m.set(1, voice="sovits", voice_id="Ireil", voice_notes=2)
    m.person(2, "Sam")
    return types.SimpleNamespace(
        cfg=cfg, voices=Voices(cfg, {"kokoro": "af_bella"}, {}), user=None, latency=0.05, commit="abc1234",
        heart=types.SimpleNamespace(memory=m, wardrobe=Wardrobe(ROOT / "dress"), mood=Mood(m)), home=None,
        phone=types.SimpleNamespace(call=None), is_ready=lambda: True, watch=Watch())


@check
def doctor_probes_what_is_really_up_and_never_shows_a_secret():
    import httpx
    from kitten import doctor
    bot = _doctor_bot()
    bot.watch.seen(1, "Minecraft", time.time() - 45 * 60 - 5)
    bot.heart.memory.jot(1, "plan", "ask how the castle went")

    def handler(req):
        if req.url.port == 9880:
            raise httpx.ConnectError("refused")
        return httpx.Response(200, json={"data": []})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await doctor.snapshot(bot, http)

    d = asyncio.run(go())
    svc = {x["name"]: x for x in d["services"]}
    assert svc["Kokoro"]["up"] and svc["Kokoro"]["link"] == "http://127.0.0.1:8880/docs"
    assert svc["GPT-SoVITS"]["up"] is False and svc["GPT-SoVITS"]["note"] == "ConnectError"
    assert "Amika server" not in svc, "only what .env turns on"
    shadow = next(p for p in d["people"] if p["name"] == "Shadow")
    assert shadow["owner"] and shadow["voice"] == "sovits" and shadow["voice_id"] == "Ireil"
    assert shadow["voice_notes"] == "always"
    assert d["journal"][0] == {"kind": "plan", "about": "Shadow", "when": "just now",
                               "text": "ask how the castle went"}, "what's on her mind"
    assert shadow["playing"] == "Minecraft · 45 min" and not next(
        p for p in d["people"] if p["name"] == "Sam")["playing"], "what each friend is playing right now"
    assert d["voices"]["speakers"] == ["Ireil", "Sakura", "YJ"]
    text = json.dumps(d)
    assert "SECRET" not in text, "a token or key reached the doctor page"
    assert ["discord token", "set"] in d["settings"]


@check
def doctor_page_is_served_only_on_this_computer():
    import socket
    import httpx
    from kitten import doctor
    bot = _doctor_bot(ear_url="")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    async def go():
        runner = await doctor.start(bot, port)
        try:
            assert all(site.name.startswith("http://127.0.0.1:") for site in runner.sites)
            async with httpx.AsyncClient() as http:
                page = await http.get(f"http://127.0.0.1:{port}/")
                status = await http.get(f"http://127.0.0.1:{port}/api/status")
            return page, status
        finally:
            await runner.cleanup()

    page, status = asyncio.run(go())
    assert page.status_code == 200 and "/api/status" in page.text
    assert status.json()["susu"]["commit"] == "abc1234"
    assert asyncio.run(doctor.start(bot, 0)) is None, "DOCTOR_PORT=0 turns it off"


def main() -> int:
    bad = 0
    for fn in CHECKS:
        try:
            fn()
            print(f"  ok  {fn.__name__}")
        except Exception:
            bad += 1
            print(f"  FAIL {fn.__name__}")
            traceback.print_exc()
    print(f"\n{len(CHECKS) - bad}/{len(CHECKS)} green")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
