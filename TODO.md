# TODO

What's next for Susu, roughly in order. Done items move to git history, not here.
Reasons and findings live in `docs/NOTES.md`.

## Now

- [ ] **Fine-tune Ireil** (later, after zero-shot listening). `.voices/elven-1..3.wav` are one
      voice style (~7.8 min total, StyleTTS2 synthetic, 48 kHz mono): train on all three.
      Zero-shot Ireil already runs from `.weights/speakers/Ireil/` (5 refs cut from elven-3).
      StyleTTS2 terms: tell listeners the voice is synthetic; no ban on training with it.
- [ ] **YJ needs more audio.** Zero-shot from `cleaned_yj_mini.wav` (38 s, only 2 usable
      refs), so it's less stable. More clean minutes, then fine-tune.
- [ ] **Train her own voice.** Fine-tune GPT-SoVITS (the checkout that came with the Amika
      server) on the owner's own audio: a more mature, girly, singer-like tone. Separate
      training venv; result goes in `vendor/tts-engine/Speakers/<id>/` and is picked with
      `/voice backend:amika voice_id:<id>`. Never train on Amika/Sakura output (their
      licenses forbid it); check the terms of any tool that made the synthetic data.
      Training audio goes in `.voices/<voice_name>/*.wav` (gitignored, one speaker per folder).
      No ElevenLabs output: their use policy bans training on it, private use included.
      Base and trained GPT-SoVITS weights live in `.weights/` (gitignored), not in OpenAmika.
- [ ] **Ship without Amika.** Run GPT-SoVITS (MIT) from `.weights/` directly, so a shipped
      Susu doesn't depend on the OpenAmika server or MekaHime's license.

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
