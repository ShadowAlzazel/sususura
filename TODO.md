# TODO

What's next for Susu, in phases. Done items move to git history, not here.
Reasons and findings live in `docs/NOTES.md`.

Tags: **☁** code and offline checks only (cloud) · **🖥** needs the PC or its GPU ·
**👂** needs a live listen or look on Discord. Most ☁ items still get one live run before "done".
**?** = waiting on a vision answer from the owner (see the bottom).

## Phase 0: finish what's open

- [ ] 👂 **Confirm barge-in on a live call.** 1.5 s join grace + 300 ms of real speech
      (`join_grace_ms`, `barge_in_ms`). She finishes her greeting and still stops when talked over.
- [ ] 👂 Full call round trip: a `heard <name>: ...` line in `logs/kitten.log` and her answer audible.
- [ ] 👂 Watch for the gateway stall from the first call (the watchdog logs a stack).
- [ ] 🖥 Turn on the Presence + Server Members intents so `PRESENCE=true` (game glances) runs live.
- [ ] 🖥 Trim her Discord role from Administrator to the invite permissions (`53562448`).

## Phase 1: a friend in DMs

- [ ] ☁ **She sees pictures.** Images and screenshots in DMs go to the brain (Haiku reads images),
      so "look at my build" or a meme gets a real answer. Never stored, only described in notes.
- [ ] ☁ **Reacts and replies like a person.** Emoji reactions instead of a reply when that fits,
      and replying to the exact message when answering an older one in a burst.
- [ ] ☁ **Follows up on your life.** Notes get an optional date ("exam friday"); the day after,
      she may ask how it went. Rides the nudge rules (opt-in, quiet hours, cap, gap).
- [ ] ☁ **A mood that lasts the day.** Sleepy late, hyper after a win, sulky after losing at rps.
      One small state in the heart, shown on the doctor page, fed into the prompt before boundaries.
- [ ] ☁ **"Last time we talked..."** A short summary per conversation, so she can bring back a
      thread from last week without embeddings. Embeddings stay off until notes stop being enough.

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

## Phase 3: play together for real

- [ ] ☁ **More games:** trivia on a topic you pick, word chain, tic-tac-toe with buttons,
      "finish my story" one line each. Scenes and openers in `render.py`.
- [ ] ☁👂 **Games on a call.** 20 questions and would-you-rather by voice, same game table.
- [ ] ☁ **Listening along.** With presence on, she sees Spotify in your status and may comment on
      a song, same rules as game glances.
- [ ] ☁ **Daily little thing.** A riddle or "pick one" in the morning for people who opted in,
      counted against the nudge cap.

## Phase 4: a face (with anime-rig) ?

- [ ] 🖥 **Susu's rig.** A layered PSD of Susu that passes anime-rig's validator.
      Needs art (Nano Banana / Krita guide in anime-rig's `docs/LAYER-SPLITTING.md`).
- [ ] ☁🖥 **She talks on screen.** A local page (doctor page tab or an OBS overlay) plays her rig
      with lip sync from the same audio her mouth sends, and the expression from her mood tag.
      Bots can't stream video into Discord, so this is for you, a stream, or the website.
- [ ] ☁ **Selfies.** Render a rig expression to PNG and send it in DMs now and then.
- [ ] ☁ **sususura.online** page (`web/`, Vercel or Netlify), with the live rig if Phase 4 lands.
      Credit MekaHime if her voices are featured.

## Phase 5: friends and reach ?

- [ ] ☁ `/friend add|remove` for the owner, so the allow-list isn't an `.env` edit.
- [ ] ☁ **A home channel.** She hangs out in one server channel, knows who's who, joins in sometimes.
- [ ] ☁👂 **Group hangouts in voice.** Several people in one call. Changes "the call sink hears
      only the callee", so only if the owner says so.
- [ ] 🖥 More than one call at a time (more home servers).

## Questions for the owner (vision)

1. Is Susu for you and a few friends, or eventually anyone who invites her? (Decides Phase 5,
   costs, and which voices can ship.)
2. Is anime-rig meant to become Susu's face? (Phase 4.)
3. Should she ever hear a group call, not just the person she called?
4. Was "notices what you're playing" meant to go further, like looking at screenshots you send
   or watching a stream?
