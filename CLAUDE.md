# sususura

A small Discord companion. Keep it small. If a change needs a new service, ask first.

## Shape (borrowed from Seraphim)

- `heart.py` is who she is. It imports nothing from discord. Surfaces (`bot.py`,
  `voice/call.py`) carry messages in and replies out, and only talk to the heart.
- **Every prompt, format and regex lives in `render.py`.** Not in the bot or the brain.
  Exception today: game scenes are in `games.py`, and `/play` openers are in `commands.py`.
  Moving them into `render.py` is a good first cleanup.
- The brain thinks; it does not format. `<think>` text never reaches a reply or memory.
- A dress (`dress/<name>.v<N>.toml`) is versioned. Never edit a version people are pinned to
  in a way that changes who she is to them. Add `v<N+1>` instead.

## Rules she keeps

- Allow-list only (`OWNER_ID`, `ALLOWED_USER_IDS`). The call sink hears only the callee.
- Nudges are opt-in, with quiet hours, a daily cap and a gap. Don't loosen those defaults.
- `/forget` deletes, it does not soften.
- Boundaries in the dress are last in the prompt, so they win.

## Working here

- `python tests/run_all.py` must be green before every commit. No Discord, model or network.
- Name each check after what it caught. Break the code once to watch a new check fail.
- Comments are short. The reasons go in `docs/NOTES.md` under the file they explain.
