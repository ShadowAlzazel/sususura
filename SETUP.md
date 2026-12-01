# Setup and run (Windows PC)

The quick version for the owner's PC. The general setup is in `README.md`.

| piece | where | port |
|---|---|---|
| Susu | `K:\code_stuff\sususura\sususura-bot` | none |
| Kokoro (voice) and speaches (whisper ears) | Docker, from `compose.yaml` | 8880, 8000 |
| Voice server (Amika, Ireil, YJ) | `K:\code_stuff\OpenAmika\OpenAmika\vendor\tts-engine` | 8002 |

Private folders in the repo root, gitignored:

- `.voices\<name>\*.wav`: training audio, one voice per folder.
- `.weights\base\`: GPT-SoVITS base models (MIT, from `lj1995/GPT-SoVITS`).
- `.weights\speakers\<id>\`: one folder per voice (Ireil, YJ). `MekaHime_Amika` there is only
  a link to her OpenAmika folder.

## First time only

1. Install Python 3.11+, Docker Desktop and git.
2. Get the code and her packages:
   ```powershell
   cd K:\code_stuff\sususura\sususura-bot
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   copy .env.example .env
   ```
3. Fill in `.env`: `DISCORD_TOKEN`, `HOME_GUILD_ID`, `OWNER_ID`, `BRAIN=anthropic` with your
   key in `ANTHROPIC_KEY`, and `AMIKA_URL=http://127.0.0.1:8002`.
4. Start Docker Desktop, then download the whisper model once (speaches won't do it itself):
   ```powershell
   docker compose up -d
   curl.exe -X POST http://127.0.0.1:8000/v1/models/Systran/faster-whisper-small
   ```
5. The voice server has its own venv, made by OpenAmika's
   `py -3.11 scripts\setup_tts.py --skip-avatar --skip-paper-doll`.

## Every time (after a reboot)

Three windows, in this order:

```powershell
# 1. ears + Kokoro (Docker Desktop must be running)
cd K:\code_stuff\sususura\sususura-bot
docker compose up -d

# 2. voice server, reading voices from .weights\speakers
cd K:\code_stuff\OpenAmika\OpenAmika
vendor\tts-engine\.venv\Scripts\python.exe vendor\tts-engine\main.py --host 127.0.0.1 --port 8002 --character MekaHime_Amika --speakers-dir K:\code_stuff\sususura\sususura-bot\.weights\speakers

# 3. Susu
cd K:\code_stuff\sususura\sususura-bot
.venv\Scripts\activate
git pull
python -m kitten --check
python -m kitten
```

`--check` should say `ok` on every row. If `ears` fails, redo the `curl.exe` line in step 4.
Logs go to `logs\kitten.log`. Stop her with Ctrl+C.

## In Discord

- `/voice backend:amika voice_id:Ireil` (or `YJ`, `MekaHime_Amika`), or
  `/voice backend:kokoro voice_id:af_bella+jf_alpha`.
- `/settings voice_notes:sometimes` (or `always`) for voice notes in DMs.
- `/call` for a call room. `/play`, `/notes`, `/forget`.
