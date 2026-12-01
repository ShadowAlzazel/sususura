# TODO

What's next for Susu, roughly in order. Done items move to git history, not here.
Reasons and findings live in `docs/NOTES.md`.

## Now

- [ ] **Fine-tune Ireil** (when the owner says go). Zero-shot Ireil and YJ already work from
      `.weights/speakers/`. `.voices/elven-1..3.wav` are one voice style (~7.8 min, StyleTTS2,
      fine to train on). Needs a separate GPT-SoVITS training install (5-10 GB, own venv,
      owner's OK). Train s2 + s1 from `.weights/base/`, put the result in
      `.weights/speakers/Ireil/`. Never train on Amika/Sakura or ElevenLabs output.
      StyleTTS2 terms: tell listeners the voice is synthetic; no ban on training with it.
- [ ] **YJ needs more audio.** Only 38 s (2 usable clips), so it wobbles. More clean minutes
      of the same voice, then fine-tune like Ireil.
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

- [ ] **Sakura voice.** `MekaHime/MekaHime_Sakura` on Hugging Face. Keep it in OpenAmika and
      link it into `.weights/speakers/` like Amika (`/voice backend:amika
      voice_id:MekaHime_Sakura`). Has its own personal-use license: read it to the owner and
      get their OK first.
- [ ] Pick favourite cute voices (Kokoro mixes like `af_bella+jf_alpha`, Amika, Sakura, Ireil) and make
      them her default in a new dress version (`susu.v2`). Leave v1 as it is.
- [ ] More GPT-SoVITS speaker folders (Japanese / Korean references give English with that
      accent). Check each voice's license first.

## Housekeeping

- [ ] Trim her Discord role from Administrator to the invite permissions (`53562448`).
- [ ] sususura.online discovery page (`web/`, Vercel or Netlify). Credit MekaHime if her
      voices are featured.
- [ ] Embeddings-based memory, only if notes stop being enough.
