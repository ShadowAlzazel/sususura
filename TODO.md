# TODO

What's next for Susu, roughly in order. Tick things off here; the reasons go in `docs/NOTES.md`.

## Voice notes in DMs (next)

- [ ] She can send real Discord voice messages (OGG/Opus + voice-message flag, duration, waveform)
      in her current `/voice` voice. Kokoro and the Amika server both output Opus; no new service.
- [ ] Per-person `/settings` toggle: voice notes on/off and how often. Opt-in, like nudges.
- [ ] Nudges may arrive as voice notes, under the same quiet hours, daily cap and gap as text.

## Calls

- [x] DAVE: pin `davey<0.2` so the session becomes ready (calls were silent both ways).
- [ ] Barge-in cuts her off on join: ignore the first ~1-2 s after the person joins (entrance
      sounds), and/or require ~300 ms of speech before she stops talking.
- [ ] Confirm a full round trip on a real call: she's heard, she hears you (`heard ...` line).
- [ ] "Shard stopped responding to the gateway" seen during calls; watch for it again.
- [ ] Later: closer to 1-on-1 calls. Bots can't place or join DM calls, so this stays a private
      2-person room; more than one call at a time needs more home servers.

## Voices

- [ ] Amika (OpenAmika voice server, `vendor/tts-engine`, port 8002): finish setup on the PC,
      set `AMIKA_URL`, test `/voice amika`. License (MekaHime personal use) accepted by the owner.
- [ ] Sakura (`MekaHime/MekaHime_Sakura`, same format, drops into the same server): read its
      license to the owner and get their own acceptance first.
- [ ] Try cute Kokoro mixes (`af_bella+jf_alpha`, `af_sky+zf_xiaoxiao`, weighted mixes) and put the
      favourite into a new dress version (`susu.v2`) as her default. Never change `v1` in place.
- [ ] Other GPT-SoVITS voice packs: check each license before use.

## Housekeeping

- [ ] Drop her Discord role from Administrator to the invite set (`53562448`).
- [ ] `--check` DAVE row prints the install hint even when it passes (cosmetic).

## Later

- [ ] sususura.online discovery page (`web/`, Vercel or Netlify).
- [ ] Embeddings-based memory if notes stop being enough.
