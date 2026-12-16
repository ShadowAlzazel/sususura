# TODO

What's next for Susu, in phases. Done items move to git history, not here.
Reasons and findings live in `docs/NOTES.md`.

Tags: **☁** code and offline checks only (cloud) · **🖥** needs the PC or its GPU ·
**👂** needs a live listen or look on Discord. Most ☁ items still get one live run before "done".

**Vision (owner, 2026-12-16):** Susu is for friends and new friends. Each person runs their own
Susu, and that's how she scales. Seeing your game (and remembering it) comes before group calls.
anime-rig is an experiment, not a plan.

## Phase 0: finish what's open

- [ ] 👂 **Confirm barge-in on a live call.** 1.5 s join grace + 300 ms of real speech
      (`join_grace_ms`, `barge_in_ms`). She finishes her greeting and still stops when talked over.
- [ ] 👂 Full call round trip: a `heard <name>: ...` line in `logs/kitten.log` and her answer audible.
- [ ] 👂 Watch for the gateway stall from the first call (the watchdog logs a stack).
- [ ] 🖥 Turn on the Presence + Server Members intents so `PRESENCE=true` (game glances) runs live.
- [ ] 👂 Send her a picture in DMs, and a 4K screenshot: she answers about what's in it.
- [ ] 🖥 Trim her Discord role from Administrator to the invite permissions (`53562448`).

## Phase 1: a friend in DMs

- [ ] ☁ **Reacts and replies like a person.** Emoji reactions instead of a reply when that fits,
      and replying to the exact message when answering an older one in a burst.
- [ ] ☁ **Follows up on your life.** Notes get an optional date ("exam friday"); the day after,
      she may ask how it went. Rides the nudge rules (opt-in, quiet hours, cap, gap).
- [ ] ☁ **A mood that lasts the day.** Sleepy late, hyper after a win, sulky after losing at rps.
      One small state in the heart, shown on the doctor page, fed into the prompt before boundaries.

### Phase 1, part 2: a simple memory model

- [ ] ☁ **"Last time we talked..."** A short summary per conversation, so she can bring back a
      thread from last week without embeddings.
- [ ] ☁ **What kind of memory is it?** Facts about you, things that happened (episodes, with a
      date), and things she saw (pictures, game screenshots, as a short description). Each kind
      fades on its own clock; reinforced ones stay. `/notes` shows all three, `/forget` deletes all three.
- [ ] ☁ Embeddings stay off until this stops being enough.

## Phase 2: calls that feel like calls

- [ ] ☁👂 **One-on-one feel.** The private room behaves like a 1:1 call: ring message with
      accept/decline buttons, "calling..." until you join, a short goodbye when you leave.
- [ ] ☁👂 **Her voice has feelings.** The reply carries a mood tag (from Phase 1); GPT-SoVITS picks
      that clip from the speaker's `emotions.json` (today it's always `neutral1`), Kokoro a matching mix.
- [ ] ☁👂 **Small listening sounds.** A short "mm" / laugh clip while you talk for a long time,
      never over your words. Off by default in CONFIG.toml.
- [ ] 👂 Pick favourite cute voices and make them her default in `susu.v2`. v1 stays as it is.
- [ ] 🖥 **Fine-tune Ireil** (when the owner says go). `.voices/elven-1..3.wav`, same GPT-SoVITS
      install, s2 + s1 from `.weights/base/` into `.weights/speakers/Ireil/`. Never Amika/Sakura or
      ElevenLabs output. StyleTTS2 terms: tell listeners the voice is synthetic.
- [ ] 🖥 **YJ needs more audio** (38 s now). More clean minutes, then fine-tune like Ireil.
- [ ] 🖥 More GPT-SoVITS speakers (JP/KR references for accents). Check each license first.
- [ ] ☁ Lift the `davey<0.2` pin once discord.py runs DAVE transitions itself.

## Phase 3: she sees your game

- [ ] 🖥 **She watches.** Opt-in, on the computer running your Susu: while Discord says you're
      playing, she takes a screenshot now and then, looks at it, and may react ("you're SO low hp").
      Same rules as game glances (opt-in, quiet hours, caps, never mid-call).
- [ ] ☁ **She remembers what she saw.** Each look becomes a short "saw" memory (Part 2), so later
      she can say "that base you built last week". Screenshots aren't kept, only her description.
- [ ] ☁ Pictures you send her of a game go through the same memory.

## Phase 4: play together for real

- [ ] ☁ **More games:** trivia on a topic you pick, word chain, tic-tac-toe with buttons,
      "finish my story" one line each. Scenes and openers in `render.py`.
- [ ] ☁👂 **Games on a call.** 20 questions and would-you-rather by voice, same game table.
- [ ] ☁ **Listening along.** With presence on, she sees Spotify in your status and may comment on
      a song, same rules as game glances.
- [ ] ☁ **Daily little thing.** A riddle or "pick one" in the morning for people who opted in,
      counted against the nudge cap.

## Phase 5: a face (anime-rig, experimental, later)

- [ ] 🖥 **Susu's rig.** A layered PSD of Susu that passes anime-rig's validator.
      Needs art (Nano Banana / Krita guide in anime-rig's `docs/LAYER-SPLITTING.md`).
- [ ] ☁🖥 **She talks on screen.** A local page (doctor page tab or an OBS overlay) plays her rig
      with lip sync from the same audio her mouth sends, and the expression from her mood tag.
      Bots can't stream video into Discord, so this is for you, a stream, or the website.
- [ ] ☁ **Selfies.** Render a rig expression to PNG and send it in DMs now and then.
- [ ] ☁ **sususura.online** page (`web/`, Vercel or Netlify), with the live rig if Phase 5 lands.
      Credit MekaHime if her voices are featured.

## Phase 6: friends and reach

- [ ] ☁ `/friend add|remove` for the owner, so the allow-list isn't an `.env` edit.
- [ ] ☁ **A home channel.** She hangs out in one server channel, knows who's who, joins in sometimes.
- [ ] ☁ **Your own Susu in one step.** Since each person runs their own, make setup something a
      friend can do: a guided `--setup`, and docs/RUNNING.md written for them, not just this PC.
- [ ] ☁👂 **Group hangouts in voice.** Owner wants it, after research on conversation theory
      (turn-taking, who she's answering, when to stay quiet). Changes "the call sink hears only the
      callee", so research and a written plan first.
