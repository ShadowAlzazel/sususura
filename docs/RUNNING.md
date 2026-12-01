# Setup and running (Windows)

How Susu runs on the owner's PC. `README.md` has the general setup; this is the exact
Windows recipe, top to bottom. Paths assume `K:\code_stuff\sususura\sususura-bot` (call it
`<susu>`) and OpenAmika at `K:\code_stuff\OpenAmika\OpenAmika` (`<amika>`).

## What runs

| piece | what | where |
|---|---|---|
| Susu | the Discord bot | `<susu>`, `python -m kitten` |
| brain | Claude Haiku (or local Ollama) | `.env`: `BRAIN=anthropic` / `openai` |
| Kokoro + whisper | default voice, and her ears on calls | Docker, `compose.yaml` |
| GPT-SoVITS | upstream api_v2 (MIT): Ireil, YJ, trained voices (`/voice sovits`) | `<susu>\.weights\engine`, port 9880, GPU |
| voice server | OpenAmika's: Amika, Sakura (local only, never shipped) | `<amika>\vendor\tts-engine`, port 8002, GPU |

## One-time setup

1. **Python 3.11+ venv for Susu**

   ```powershell
   cd <susu>
   py -3.13 -m venv .venv
   .venv\Scripts\python.exe -m pip install -r requirements.txt
   copy .env.example .env      # then fill it in (Discord token, ids, ANTHROPIC_KEY, ...)
   .venv\Scripts\python.exe tests\run_all.py    # must be all green
   ```

   `davey` must stay below 0.2 (pinned in `requirements.txt`), or calls are silent.

2. **Discord app**: see README "Setup". Intents: none needed unless `PRESENCE=true`.
   Invite with `bot` + `applications.commands`, permissions `53562448`.

3. **Kokoro + whisper (Docker Desktop)**

   ```powershell
   docker compose up -d
   # speaches does not fetch its model by itself; once, after the first start:
   Invoke-WebRequest http://127.0.0.1:8000/v1/models/Systran/faster-whisper-small -Method Post
   ```

4. **GPT-SoVITS** (optional; Kokoro works without it). Upstream, MIT, nothing from OpenAmika:

   ```powershell
   .venv\Scripts\python.exe -m kitten.setup_sovits      # --cpu without an NVIDIA GPU; --dry-run to look first
   ```

   It clones a pinned commit into `.weights\engine`, builds its own venv with CUDA torch, and
   fetches the pretrained models. It saves `SOVITS_ENGINE_DIR` and
   `SOVITS_URL=http://127.0.0.1:9880` in `.env`. Running it again only redoes what's missing.
   Then `/voice backend:sovits voice_id:Ireil` (any folder in `.weights\speakers`).

5. **OpenAmika voice server** (only for Amika and Sakura, which stay on this PC)

   ```powershell
   cd <amika>
   py -3.11 scripts\setup_tts.py --skip-avatar --skip-paper-doll   # ~9 GB; asks to accept Amika's license
   ```

   Base weights (MIT, `lj1995/GPT-SoVITS`) live in `<susu>\.weights\base\`
   (`s1v3.ckpt`, `s2Gv2ProPlus.pth`). Each voice is a folder in `<susu>\.weights\speakers\`:
   `character.json`, `references\emotions.json` and the reference clips. `MekaHime_Amika`
   there is a junction to `<amika>\vendor\tts-engine\Speakers\MekaHime_Amika`.
   `.weights\` and `.voices\` are gitignored.

   In `.env`: `AMIKA_URL=http://127.0.0.1:8002`.

## Every time (after a reboot)

Double-click **`Start_Susu.bat`** in the repo root (Docker Desktop must be running). It:

1. runs `docker compose up -d` (Kokoro + whisper) and fetches the whisper model if missing,
2. starts the GPT-SoVITS voice server in the background if `AMIKA_URL` is set and it isn't up
   yet (log: `logs\voice-server.log`), and waits for `/ping`,
3. runs Susu in that window. Close it or Ctrl-C to stop her; the voice server and Docker keep
   running (stop them from Task Manager / `docker compose stop`).

`Start_Susu.bat --no-bot` brings up only the services.

### Local paths

All machine-specific paths live in `.env` (gitignored). The first `Start_Susu.bat` asks for
the voice server folder and saves it as `VOICE_ENGINE_DIR`. To see every path at once:

```powershell
.\Start_Susu.bat --paths
```

| key | default | what |
|---|---|---|
| `VOICE_ENGINE_DIR` | (asked once) | GPT-SoVITS server folder with `main.py` + `.venv` |
| `VOICE_CHARACTER` | first speaker | voice the server loads first |
| `SPEAKERS_DIR` | `.weights\speakers` | voice folders the server loads |
| `WEIGHTS_DIR` | `.weights` | base and trained GPT-SoVITS weights |
| `VOICES_DIR` | `.voices` | private voice data for training |
| `LOG_DIR` | `logs` | `kitten.log`, `voice-server.log` |

### By hand

The same thing, each in its own terminal:

```powershell
# 1. Docker Desktop must be running, then:
cd <susu>; docker compose up -d

# 2. voice server (skip if you only use Kokoro); ready when /ping says ok (~30 s)
cd <amika>\vendor\tts-engine
.venv\Scripts\python.exe main.py --port 8002 --host 127.0.0.1 --character MekaHime_Amika --speakers-dir <susu>\.weights\speakers

# 3. Susu
cd <susu>
.venv\Scripts\python.exe -m kitten --check   # every row should say ok
.venv\Scripts\python.exe -m kitten
```

Stop with Ctrl-C in each terminal (`docker compose stop` for Kokoro/whisper).

## Updating

```powershell
cd <susu>
git pull
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe tests\run_all.py
# then restart Susu
```

## Using her

- DM her, or @mention her in the home server.
- `/voice`: `kokoro` (voice id e.g. `af_bella+jf_alpha`), `sovits` (voice id `Ireil`, `YJ`,
  or any folder in `.weights\speakers`), or `amika` (`MekaHime_Amika`, `MekaHime_Sakura`).
- `/settings voice_notes:always` for voice notes in DMs.
- `/call` opens a private voice room and DMs you the link.

## Where to look

- **Doctor page:** <http://127.0.0.1:8765> while she runs. Every service with a live status dot,
  her voices, everyone's settings and the paths. Read-only.

- `logs\kitten.log`: Susu (rotates 5 x 5 MB). Look for `voice note to`, `heard`, `barge-in`,
  `ears {...} | dave ...`.
- `--check`: config, brain, DAVE version, voices, whisper model.
- Voice server: its terminal, or `http://127.0.0.1:8002/api/health`.
