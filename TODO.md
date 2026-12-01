# TODO

What's next for Susu, roughly in order. Done items move to git history, not here.
Reasons and findings live in `docs/NOTES.md`.

## Now

- [ ] **Voice notes in DMs: test live.** Built (`/settings voice_notes:sometimes|always`,
      `kitten/voice/note.py`). Check one arrives as a playable voice message with a waveform.
- [ ] **Amika voice.** OpenAmika's GPT-SoVITS server (`vendor/tts-engine`) installing on the
      owner's PC. Then `AMIKA_URL=http://127.0.0.1:8002` in `.env`, restart, try
      `/voice backend:amika`. License accepted 2026-12-01 (personal use, 18+, credit MekaHime).

## Calls

- [ ] **Barge-in cuts her off.** DAVE works now (davey < 0.2), but she stops ~0.15 s into each
      clip because sound from the caller (likely Discord's entrance sound) counts as talking.
      Fix: ignore the first 1-2 s after they join, and/or need ~300 ms of real speech
      before she stops.
- [ ] Confirm a full round trip on a call: a `heard <name>: ...` line in `logs/kitten.log`
      and her answer audible.
- [ ] Watch for the gateway stall seen on the first call ("stopped responding to the
      gateway"). The PC's watchdog logs a stack if it happens again.
- [ ] **One-on-one calls.** Bots can't place or join DM calls, so a call is a private
      2-person room in her home server. Make that feel like a 1:1 call (pipe it later).
- [ ] Lift the `davey<0.2` pin once discord.py runs DAVE transitions itself.
- [ ] More than one call at a time (more home servers).

## Voices

- [ ] **Sakura voice.** `MekaHime/MekaHime_Sakura` on Hugging Face drops into the same Amika
      server (`/voice backend:amika voice_id:MekaHime_Sakura`). Has its own personal-use
      license: read it to the owner and get their OK first.
- [ ] Pick favourite cute voices (Kokoro mixes like `af_bella+jf_alpha`, Amika, Sakura) and make
      them her default in a new dress version (`susu.v2`). Leave v1 as it is.
- [ ] More GPT-SoVITS speaker folders (Japanese / Korean references give English with that
      accent). Check each voice's license first.

## Housekeeping

- [ ] Trim her Discord role from Administrator to the invite permissions (`53562448`).
- [ ] sususura.online discovery page (`web/`, Vercel or Netlify). Credit MekaHime if her
      voices are featured.
- [ ] Embeddings-based memory, only if notes stop being enough.
