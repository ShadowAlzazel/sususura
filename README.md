# sususura

**Susu** is the e-kitten of [sususura.online](https://sususura.online): a small Discord companion. She texts you in DMs, plays pretend games with you, notices what
you're playing, and calls you with a cute voice.

Her default dress is a sleepy-chaotic catgirl. Rewrite her in
`dress/susu.v1.toml`.

Built from pieces of my other projects:

| from | what |
|---|---|
| **Seraphim** | the brain (`heart.py`) knows nothing about Discord; every prompt lives in `render.py`; the call sink (early endpointing, partial transcripts during pauses, barge-in); her thoughts never reach her reply |
| **OpenAmika** | allow-list and the "tell strangers their id" reply; turns she starts herself; the GPT-SoVITS voice server as a backend |
| **AIRI** | the idea of a Discord voice companion with a pluggable TTS pipeline |
| **Null Colony / Numen** | the persona is a versioned **dress**. Each person stays on the version they met until `/dress upgrade` |

## What she does

- **Texts.** DM her or @mention her. She waits about 1.4 s so a burst of messages is answered
  together, then replies in short separate messages with a typing delay, like a person.
  Sometimes she just reacts with an emoji, and when she answers something older she replies to it.
- **Sees pictures.** Send her a screenshot or a meme in DMs (or with an @mention) and she
  looks at it. She remembers that you sent one, not the picture itself (`see_pictures` in CONFIG.toml).
- **Calls.** `/call`, or the 📞 button she sometimes sends. **Discord bots can't ring a DM call**
  (the API has none), so she opens a private voice room in her home server, joins it, and sends
  you the link. If you're already in voice there, she pulls you in. She hangs up 60 s after you
  leave. Talking over her interrupts her.
- **Sends voice notes.** With `/settings voice_notes:sometimes` (or `always`) she answers some
  DMs with a real Discord voice message in your `/voice` voice, for when you can't call.
- **Plays.** `/play` covers `pretend` ("we're playing Valorant": she narrates her side),
  `20 questions`, `would you rather` and `rock paper scissors` (with buttons). A game ends
  itself after 30 idle minutes.
- **Notices.** With `PRESENCE=true` she sees when a friend starts a game and may DM them
  about it. Every 30-60 s she also looks at who's still playing, and after half an hour she
  may say something ("still on Minecraft? I want to watch you play more"). Same opt-in, quiet
  hours and daily cap as every nudge, at most one game comment per 2 h, never mid-chat or on a call.
- **Has moods.** One for the day (cozy, hyper, sleepy, dreamy) that colours how she talks. Losing
  at rock-paper-scissors makes her sulky for a while, and a day with nobody around makes her lonely.
- **Has a life while you're away.** When nobody's talking to her she sometimes thinks about
  someone, writes them a tiny story, or plans something to bring up next time (at most every
  20 min, 24 a day). It stays in her journal and colours her next DM; a story may become a nudge.
  `/forget` erases it. The doctor page shows what's on her mind.
- **Starts conversations.** Only if you opt in with `/settings nudges:true`. She respects
  quiet hours, a daily cap (3), and a gap (6 h), and won't nudge someone she just talked to.
- **Remembers.** Three kinds of things: facts about you (every 8 messages she writes down new
  ones), what happened (a line about each talk once it's over, and dated plans like "exam
  friday"), and what you showed her (a line per picture). Each fades on its own clock (60, 30 and
  14 days) unless it comes up again. The day after a dated plan she may ask how it went, if
  you've opted into nudges. `/notes` shows all of it, and `/forget` deletes everything about you.
- **Doctor page.** While she runs, <http://127.0.0.1:8765> shows what's really up (each
  service probed live), her voices, everyone's settings and paths. Read-only, this computer only.
- **Voices per person.** `/voice backend:kokoro voice_id:af_sky`. Each friend picks theirs.

## Setup

On Windows with the GPT-SoVITS voices, follow [docs/RUNNING.md](docs/RUNNING.md) step by step.

**Two config files:** [`CONFIG.toml`](CONFIG.toml) holds every launch setting (brain model,
voices, call timing, nudges, idle life, ports, paths), commented, safe to commit. `.env` holds
only secrets and Discord ids (copy `.env.example`). A value in `.env` wins over `CONFIG.toml`.

1. **Discord app.** Create one at <https://discord.com/developers/applications>. Under Bot, copy
   the token. Turn on *Presence* and *Server Members* intents only if you want `PRESENCE=true`.
   She doesn't need *Message Content*: DMs and @mentions are readable without it.
2. **Invite her** to her home server with the `bot` and `applications.commands` scopes and
   permissions `53562448` (View, Send, History, Reactions, Embeds, Manage Channels, Connect,
   Speak, Move Members, Voice Activity). Discord only lets her DM people who share a server
   with her, so friends join this server.
3. **Ears and voice.** Run `docker compose up -d` for Kokoro (voice) and speaches (whisper),
   both on CPU. speaches doesn't download its whisper model by itself, so once it's up run
   `curl -X POST http://127.0.0.1:8000/v1/models/Systran/faster-whisper-small`, or every
   transcription fails and she can't hear calls (`--check` shows it on the *ears* row).
   Add GPT-SoVITS or OpenAmika's server in `CONFIG.toml` (`[voices]`), ElevenLabs' key in `.env`.
   You also need **opus** installed (`apt install libopus0` / `brew install opus`; on Windows
   discord.py ships it).
4. **Run her:**
   ```bash
   python -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   cp .env.example .env        # secrets and Discord ids
   # launch settings: edit CONFIG.toml (brain, voices, timing, ports)
   python -m kitten --check    # every row should say ok
   python -m kitten
   ```

## Layout

```
kitten/
  heart.py      who she is when she answers (no Discord in here)
  render.py     every prompt, format and regex
  brain.py      OpenAI-compatible or Claude (BRAIN=anthropic) streaming; drops <think> blocks
  memory.py     SQLite: people, turns, notes, nudge log
  dress.py      versioned persona files
  games.py      pretend-play scenes + rock-paper-scissors
  nudges.py     turns she starts herself, and the rules that hold her back
  mood.py       her mood for the day, and what bends it
  bot.py        the Discord surface: DMs, mentions, presence
  doctor.py     read-only status page on 127.0.0.1:8765 (+ doctor.html)
  commands.py   slash commands and buttons
  voice/
    sink.py     call audio in: DAVE decrypt, opus decode, endpointing
    ear.py      speech to text
    tts.py      kokoro | sovits | amika | elevenlabs
    speakers.py GPT-SoVITS speaker folders (.weights/speakers/<id>)
    mouth.py    sentences out, synthesized one ahead
    note.py     voice notes: Ogg Opus + waveform for Discord voice messages
    call.py     the "phone": private room, greeting, barge-in, hang-up
dress/susu.v1.toml
tests/run_all.py   offline checks, no Discord/model/network
```

## Limits worth knowing

- **One call at a time per server.** Discord lets a bot sit in one voice channel per guild. To
  take more calls at once, give her more home servers (not built yet).
- **Voice receive isn't officially supported by Discord.** It works through
  `discord-ext-voice-recv`. Since March 2026 every call is DAVE end-to-end encrypted, and that
  library only removes the transport layer, so `voice/sink.py` decrypts the DAVE layer itself
  with the connection's `davey` session. This path has offline checks but hasn't been tested on
  a live call yet. If she hears nothing, check `sink.dropped` in the logs first.
- **Memory is small on purpose:** recent turns plus notes, no embeddings. If she outgrows it,
  Seraphim's hippo is the next step.

Per Aspera, Ad Astra.
