# Notes: why things are the way they are

## voice/sink.py

- **DAVE.** Discord has required end-to-end encrypted voice since 1 March 2026.
  discord.py 2.7 + `davey` handles *sending* and the MLS handshake. `discord-ext-voice-recv`
  (0.5.x) strips only the transport encryption, so the opus it hands a sink is still a DAVE
  frame. The sink asks for opus (`wants_opus = True`), runs
  `vc._connection.dave_session.decrypt(user_id, MediaType.audio, frame)`, then decodes with
  its own per-speaker `discord.opus.Decoder`. If a frame fails to decrypt, it's allowed
  through only when davey says that user is in passthrough (during a transition), and dropped
  otherwise. **Seraphim's Discord surface has the same gap:** it pins `discord.py>=2.4`
  and decodes PCM in voice_recv, so calls there either get 4017 on connect or decode
  garbage. Porting `open_dave` and `dave_session` fixes it.
- **First live call (1 Dec 2026):** she joined and Kokoro rendered her greeting, but nobody
  heard it and she heard nothing back. Two changes from that:
  - When the call is E2EE (`dave_protocol_version` set) but the davey session isn't ready,
    frames are dropped (`dave_not_ready`). They used to pass through still encrypted, decode
    to noise, count as speech, and barge-in cut her off before she said a word.
  - `sink.stats` counts packets by the stage they stop at, and every 5 s while they change
    the log gets an `ears {...} | dave ...` line. `mouth` logs each clip it plays, and
    `call` logs each barge-in. Read those first when a call goes quiet.
- **Barge-in needs real speech.** On the DAVE-working call she stopped ~0.15 s into every
  clip: any decoded packet from the caller counted as talking (likely their join sound).
  Now a burst must hold `barge_in_ms` (300) of 20 ms frames above about -40 dBFS, and
  nothing cuts her off for `join_grace_ms` (1500) after the caller walks in (`call.py` calls
  `sink.joined`). The audio still reaches the ear; only the stop is gated. Caught by
  `a_join_sound_or_a_blip_doesnt_cut_her_off_but_real_speech_does`.
- **Silent both ways = davey 0.2.** Second live call: her ring went green but nobody heard
  her, and every frame from the caller was `dave_not_ready`. The session sat at
  `status=active epoch=1 users=2 ready=False`. davey 0.2 split key switching into
  `prepare_transition` / `execute_transition` after `process_commit` / `process_welcome`;
  discord.py 2.7.1 was written for 0.1.x and never calls them, so `ready` never turns True,
  she sends opus without the E2EE layer (clients drop it), and can't decrypt anyone.
  `requirements.txt` pins `davey<0.2` and `--check` fails on 0.2+. Caught by
  `davey_0_2_is_refused_because_its_session_never_becomes_ready`. Lift the pin when
  discord.py calls the transitions itself.
- `write()` runs on discord.py's voice thread every 20 ms per speaker. It only decrypts,
  decodes and appends. All decisions happen on the 20 ms asyncio tick (from Seraphim).
- Resampling keeps its remainder, so there's no click at packet boundaries for whisper to
  hear as noise (from Seraphim).

## brain.py

- `BRAIN=anthropic` runs Claude through the Anthropic SDK (`ClaudeBrain`), default
  `claude-haiku-5-5`. Not through an OpenAI-compatible shim: Haiku 5.5 rejects a non-default
  `temperature` with a 400, and `Brain` always sends one. `ClaudeBrain` takes the argument and
  drops it. Caught by `claude_is_never_sent_a_temperature_haiku_rejects_it`.
- Thinking is off and effort is `low`: she sends one or two lines, and with thinking on the
  thinking tokens come out of `max_tokens` (120 on calls), which would cut her off.
- The Messages API wants a user turn first. A DM she opened herself (a nudge) starts with
  hers, so `for_claude` puts `render.CONVO_OPENS` in front.
- `ANTHROPIC_KEY` is read as well as `ANTHROPIC_API_KEY`, since that's the name the first
  live `.env` used.

## voice/note.py

- Voice notes are real Discord voice messages: an Ogg Opus upload with flag `1 << 13`,
  `duration_secs` and a base64 `waveform` on the attachment, and no text. discord.py's
  `File` can't carry those fields, so `bot.send_note` posts the multipart form itself.
- Encoded here with discord.py's own libopus `Encoder` and a small Ogg muxer, so no ffmpeg
  (not on Windows by default) and it works with every voice backend. Pages are cut before
  255 lacing segments, the last granule is pre-skip + the real length, and the CRC is Ogg's
  (poly 0x04C11DB7, no reflection). Caught by
  `a_voice_note_is_an_ogg_opus_file_that_decodes_to_the_same_length`.
- DMs only, per person in `/settings voice_notes` (off by default; sometimes = 30%).
  A nudge can be a voice note, but the nudge rules are unchanged.
- A note is written with the dress's `text_style` plus a "short voice message" line from
  `render.system`, not `voice_style`: v1's voice_style says "on a voice call".
- If synthesis or the upload fails, she texts the same reply instead.

## voice/mouth.py

- `discord.PCMAudio` returns `b""` for a last frame shorter than 20 ms, which ends playback
  there. Every clip lost its tail, and clips under 20 ms played nothing. `whole_frames`
  pads with silence. Caught by `the_mouth_plays_in_order_and_barge_in_drops_the_queue`.
- Synthesis starts when a sentence is *said*, not when it is *played*, so sentence 2 is
  rendering while sentence 1 plays.

## render.py

- `**bold**` used to be eaten by the `*action*` stripper, so "check **now**" was spoken as
  "check". Bold is unwrapped first. Caught by `speakable_strips_what_a_tts_would_read_out_loud`.
- The hour is written as `hour % 12 or 12`, not `%-I`. `%-I` is glibc-only: on Windows
  strftime raises, so every reply crashed before reaching the brain. Caught by
  `the_hour_in_her_prompt_has_no_leading_zero_and_works_on_windows` on the first Windows run.
- Game scenes, `/play` openers, the rock-paper-scissors cue and the call-join cue moved here
  from `games.py`, `commands.py` and `voice/call.py`. `Game.scene()` still owns the state
  (idle timer, question count) and asks `render.scene()` for the words.
  `prompts_and_stage_directions_live_only_in_render` fails if a bracketed cue or a literal
  system prompt shows up in any other file.

## __main__.py

- Logs go to the console and to `logs/kitten.log` (`LOG_DIR`), rotating at 5 MB with 5
  old files kept, so a long run can't fill the disk. `logs/` is gitignored: the log has
  people's names and what they said. Caught by `logs_land_in_a_gitignored_folder_on_disk`.
- The *ears* row asks the ear server for `/models`. On the first PC run speaches had never
  downloaded `WHISPER__MODEL`, so every transcription 404'd and calls were silently deaf.
  It only looks at the model list, so Groq/OpenAI pass too. Caught by
  `check_flags_a_whisper_model_speaches_never_downloaded`.

## bot.py

- No Message Content intent: DMs and messages that @mention her include content without it
  (OpenAmika does the same). Presence and Members are privileged and only turned on with
  `PRESENCE=true`.
- Debounce of 1.4 s: people send "hi" / "wait" / "u there" as three messages. Answering each
  one feels like a bot.
- **Pictures.** Attachments arrive in DMs and mentions without Message Content too. A burst's
  pictures (png, jpeg, gif, webp; at most 4) go to the brain as image parts with that turn only;
  memory and the JSONL journal keep `[sent a picture]`, never the bytes, so old pictures aren't
  resent and `/forget` has nothing extra to find. One bigger than 1568 px is fetched through
  Discord's media proxy at that size (`?width=&height=`): Claude scales bigger ones down anyway,
  and a 4K PNG screenshot is past its 5 MB limit. The type is read from the bytes, since the
  proxy can hand back another format. A brain that refuses images (a text-only local model)
  gets the words plus `[sent a picture you can't see]` on a second try
  (`a_brain_that_cant_see_still_gets_the_words`); `see_pictures = false` skips the download.
- **Reactions.** In texts (not calls or voice notes) her prompt says she may start with
  `[react: 😂]`; the bot puts that emoji on their last message and sends the rest, or nothing.
  The tag stays in her stored turn so history shows she reacted. An emoji Discord refuses is
  sent as text instead. Caught by `she_can_answer_with_just_a_reaction_and_replies_to_a_message_she_answers_late`.
- **Replying to the right message.** If anything landed after their last message by the time she
  answers (her answer to their previous burst, or someone else in a server), her first message
  is a Discord reply to theirs. discord.py doesn't keep `last_message_id` for DMs, so
  `on_message` records the newest id per channel itself, her own messages included.

## voice/call.py

- There is no API for a bot to place a DM call. A "call" is a private 2-person voice room in
  the home server. Bots can join one voice channel per guild, hence one call at a time.
- The bot's own overwrite doesn't include `manage_channels`. Granting that in an overwrite
  can require Manage Roles. Guild-level Manage Channels is enough to create and delete rooms.

## start.py

- `--check` makes every voice engine speak `render.VOICE_CHECK_LINE` for real (ElevenLabs
  skipped: it costs credits), and Start_Susu runs it before her. The sovits path passed every
  mocked check but failed twice on the PC (torchcodec, resampy) and the owner found it by DMing
  her. Caught by `check_makes_every_voice_really_speak_and_names_the_one_that_cant`.

- `Start_Susu.bat` runs `python -m kitten.start`: Docker, the whisper model, the GPT-SoVITS
  voice server, then her. Each step is skipped when it's already up, so a second run is safe.
- Local paths live in `.env` (already gitignored and per machine) rather than a new file. The
  voice server folder is asked for once and saved with `dotenv.set_key`; `--paths` lists them.
  `local_paths_come_from_env_with_repo_defaults_and_the_voice_server_gets_them` guards the
  defaults and the server command.
- The voice server runs without a window and keeps running after Susu stops, so a bot restart
  doesn't reload ~2 GB of models.

## voice/tts.py (sovits) and voice/speakers.py

- Shipping without Amika: `/voice sovits` talks to upstream GPT-SoVITS `api_v2.py` (MIT). A
  voice id is a folder in `SPEAKERS_DIR` in the same shape OpenAmika uses (`character.json`
  with `llm_model`/`vocoder_model`/`language`, `references/emotions.json` with
  `{label: {audio, text}}`), so one folder works on both servers.
- A speaker without its own `.ckpt`/`.pth` uses the base weights in `.weights/base` (zero-shot).
  Weights are swapped with `set_gpt_weights`/`set_sovits_weights` only when they change, because a
  swap reloads models (seconds); one lock keeps a swap and its `/tts` together.
  `sovits_swaps_weights_only_when_the_speaker_changes` guards it.
- `/voice` suggests voice ids from the speaker folders (sovits and amika read the same
  `.weights/speakers`), so a new folder like `MekaHime_Sakura` shows up without a code change.
  Caught by `voice_ids_are_suggested_from_the_speaker_folders_so_sakura_shows_up`.
- Paths sent to api_v2 are absolute, because it resolves them from its own folder.
- First live run: `/tts` answered 400 because torchaudio 2.9 reads audio only through torchcodec
  (not installed; needs FFmpeg DLLs on Windows). `voice/sovits_launch.py` starts upstream
  `api_v2.py` unmodified, after pointing `torchaudio.load` at soundfile, the same fix OpenAmika
  uses. It runs in the engine's venv, so it imports nothing from kitten. Caught by
  `sovits_reads_reference_clips_without_torchcodec`.
- Amika and Sakura are MekaHime packs: personal use on this PC only, never trained on, never
  bundled. A shipped Susu has only GPT-SoVITS, the base weights and the owner's own voices.

## setup_sovits.py

- Pinned to the GPT-SoVITS commit OpenAmika tested (`b4570b8`), so an upstream change can't
  break her voice on a fresh install. Torch 2.9.1 + cu128 matches the PC's GPU setup.
- The first PC run hit WinError 32: two installs ran into one venv at once (or antivirus held a
  fresh scipy file). A lock file next to the engine folder lets one install run at a time, and
  pip steps retry once after 10 s. Caught by
  `two_gpt_sovits_installs_cant_run_at_once_and_a_locked_file_gets_a_retry`.
- Upstream `requirements.txt` misses `resampy`, which `TTS.py` uses to resample reference
  clips (the second live 400). The requirements step adds `resampy==0.4.3`, OpenAmika's pin.
- The third live miss: `fast_langdetect/lid.176.bin` (fastText language ID, CC-BY-SA 3.0) wasn't
  in `pretrained_models`, so any speaker with a Chinese prompt (Amika, Sakura) failed. The
  model step downloads it from fastText's own URL.
- `python -m kitten --check --all-voices` speaks through every speaker folder on sovits and
  amika, which is how that one was found.
- Every step is safe to repeat. `gpt_sovits_installs_pinned_and_starts_from_its_own_folder`
  checks the pin and that nothing in it names Amika or MekaHime.

## doctor.py

- The owner wanted to *see* what's really running instead of trusting replies. A read-only page
  at `http://127.0.0.1:8765` (`DOCTOR_PORT`, 0 = off) probes each service live every 5 s and
  shows voices, people's settings and paths. It uses aiohttp, which discord.py already brings,
  so no new dependency or service.
- Bound to 127.0.0.1 only (`doctor_page_is_served_only_on_this_computer`). Tokens and keys show
  as set/missing, never their value, and no message text is included
  (`doctor_probes_what_is_really_up_and_never_shows_a_secret`).
- The page is a static `doctor.html` that renders `/api/status` with `textContent`, so names
  can't inject HTML. Nothing on it changes anything.

## idle.py

- The owner wanted her to have a life while nobody's talking: notice games, think, write little
  stories, plan. One slow loop looks around every `IDLE_EVERY_S` (45 s, jittered to 30-60 s). A
  look costs nothing; most looks do nothing.
- Games (only with `PRESENCE=true`, since without the intents Discord never shows them): `Watch`
  keeps (game, since) per person, fed by both the presence event and the loop, so a game already
  running when she wakes counts too and the same game is never "news" twice. `may_glance` sits on
  `may_nudge` and doesn't loosen it (opt-in, quiet hours, daily cap, 2 h game gap). It adds: 30 min
  into the game, not within 10 min of them talking to her, not on a call with them, and a 15% roll
  per look (`a_long_game_gets_a_glance_but_not_mid_chat_on_a_call_or_twice_in_two_hours`). The prompt
  asks her not to sound like she's tracking them.
- Thinking is the only part that costs: one brain call per thought, at least `MUSE_EVERY_MIN` (20)
  apart and at most `MUSE_PER_DAY` (24) a day, so a day on Haiku is cents. Never while someone is
  talking to her or she's on a call (`she_thinks_only_when_idle_on_a_gap_and_under_the_daily_cap`).
  She thinks about people she's talked to in the last 14 days, the most recent most often.
- What she thinks goes in the `journal` table, never straight to anyone. Fresh entries (2 days)
  join her DM prompt under "On your mind", before the boundaries so those still win; not in servers,
  where others read along. A story or plan can become the reason for a normal nudge, which still
  follows every nudge rule, and is marked shared so she sends it once
  (`a_thought_colours_her_next_reply_and_a_story_is_sent_once_in_a_nudge`). `/forget` deletes the
  journal about that person too. The doctor page shows the last six entries.

## memory.py: three kinds of memory

- The owner asked for a simple memory model (Phase 1 part 2), no embeddings. One `notes` table,
  a `kind` column: **fact** (about them, 60 days), **episode** (what happened, 30 days),
  **saw** (a picture they sent, 14 days). Each kind fades on its own clock, and the same text
  again reinforces it instead of adding a copy. Old databases gain the columns; their notes
  become facts (`an_old_notes_table_gains_kinds_and_keeps_its_facts`).
- Facts come from the note-taking pass as before. That pass now also writes dated plans as
  `- [YYYY-MM-DD] math exam`, given their local date, and those become episodes with `due`.
- An episode without a date is a diary line about a talk. A talk is over when they haven't
  written for 2 h (`idle.talk_over`); the idle loop then calls `heart.wrap_up` once: pending
  notes first, then one line if they wrote at least `wrap_up_after` (3) messages. The newest
  wrapped turn id sits in `state` (`wrapped:<id>`), so a talk is written up once and a restart
  doesn't redo it. Never mid-call, and one brain call per look.
- What she saw: after a reply with pictures, one more call asks for a line per picture. Only
  the line is kept.
- In DMs her prompt gets "## Lately" (the newest `lately_in_prompt` episodes and sightings, with
  "yesterday", "3 days ago") and "## Coming up" (dated things from today on). Not in servers,
  where others read along.
- **Follow-ups.** From the day after a dated thing, for 3 days, she may DM to ask how it went.
  It's a normal nudge (opt-in, quiet hours, cap, gap) and it's asked once (`asked`). Caught by
  `a_talk_that_ends_becomes_a_diary_line_and_a_dated_plan_gets_asked_about_the_day_after`.
- `/notes` lists all three kinds; `/forget` deletes all of them and the wrap-up mark.

## mood.py

- The owner wanted her to have a mood that lasts the day. One mood a day (cozy, hyper, sleepy,
  dreamy), picked the first time she needs it after local midnight and kept in the `state`
  table, so a restart doesn't reroll it. Something that happens wins for 3 hours: losing at
  rock-paper-scissors makes her sulky, winning makes her smug, writing a story makes her dreamy.
  If nobody has talked to her for a day she's lonely, until someone does.
- No brain call: it's a word and a reason key. `render.mood_line` turns them into one prompt line
  under "## Your mood", before the boundaries so those still win, and asks her not to announce it.
  The doctor page shows it next to her dress. Phase 2 can use the same word to pick a voice clip.
- It's hers, not per person, so `/forget` has nothing to remove here.
- Caught by `her_mood_holds_for_the_day_bends_after_a_game_and_reaches_her_prompt_before_the_boundaries`.
  That check also covers a message she starts (a nudge, a `/play` opener, an rps round): those
  prompts leave out the reaction line, and a stray `[react: ...]` is stripped, since there's
  nothing to react to.

## journal.py

- The owner wanted a copy of everything outside SQLite so a broken `kitten.db` loses nothing,
  in the same JSONL shape as their other project: `ts, iso, session, role, content, user, origin,
  surface, medium, room`, and on her lines `latency_ms, recalled` (note ids in the prompt),
  `model, usage, finish, brain_notes` from the brain. `user_id` is added so `/forget` can find lines.
- One file a month in `JOURNAL_DIR` (default `data/journal`, gitignored; blank = off). UTF-8 with
  emoji as-is, flushed per line. Origins: `[DISCORD:TEXT|NOTE|VOICE]` for turns, `[IDLE:NUDGE]` for
  nudges, `[IDLE:THOUGHT|PLAN|STORY]` for her journal (medium `private`).
- Memory writes it, so every turn and thought goes through one place. A write that fails is
  logged and dropped; the reply still goes out (`a_journal_that_cant_be_written_never_stops_a_reply`).
- `/forget deletes, it does not soften`, so forget rewrites every file without that person's lines
  (`every_turn_and_thought_lands_in_the_jsonl_journal_and_forget_scrubs_it_there_too`).
- Usage: OpenAI-style servers are asked for it with `stream_options.include_usage`; Claude's comes
  from the stream's final message. Claude never gets a temperature, which the line notes.

## config.py: CONFIG.toml

- Launch settings moved out of `.env` into a committed, commented `CONFIG.toml` so they're easy to
  find and edit. `.env` keeps only secrets, Discord ids and this PC's install folders.
- `apply_config_file()` copies `CONFIG.toml` into the environment for keys the environment left
  unset or blank, so `.env` (and real env vars) still win and everything downstream keeps reading
  `os.environ`. Keys are env names in lowercase; sections are only for reading.
- Secret names are skipped even if they appear in `CONFIG.toml`, since the file is committed.
  Caught by `config_toml_fills_settings_but_env_wins_and_secrets_never_come_from_it`, which also
  failed when a blank `.env` line was allowed to hide `CONFIG.toml`.
- `[tuning]` (`config.Tuning`) replaced the hardcoded per-turn numbers: history size (24), notes in
  the prompt (15), reply/spoken/opener/share/muse/note-taking token caps (300/120/120/260/220/200),
  temperature, note-taking cadence, message split, debounce, voice-note share, idle chances.
  Defaults equal the old constants, so an empty `[tuning]` changes nothing. `Heart` takes the
  Tuning (tests pass none and get the defaults). Caught by
  `tuning_from_config_sets_her_prompt_size_and_reply_limits`, which failed when the history size
  was ignored. Nudge safety numbers (`GAME_NUDGE_GAP_S`, `IDLE_BEFORE_NUDGE_S`) stay in code on
  purpose: CLAUDE.md says not to loosen those defaults.

## bot.py (presence fallback)

- `presence = true` in CONFIG.toml with the portal's Presence/Server Members intents still off made
  Discord refuse the login, so a plain restart left her offline. `start_with_fallback` catches
  `PrivilegedIntentsRequired`, logs why, and starts her again without presence; the doctor page
  says "off: turn on the ... intents" (`presence_on_with_the_portal_intents_off_starts_her_without_it_instead_of_offline`).
  With presence already off the error is real and still surfaces.
- A refused login made the retry wait about a minute, so before logging in she asks the portal
  (`GET /applications/@me`, the GATEWAY_PRESENCE and GATEWAY_GUILD_MEMBERS flags or their _LIMITED
  versions) and starts without presence right away. If Discord can't be asked, the catch still covers it. `close()` now also stops the
  doctor page and the idle/nudge loops, so the second start can bind the port again.
