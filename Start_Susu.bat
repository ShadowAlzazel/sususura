@echo off
rem Starts Docker (Kokoro + whisper), the GPT-SoVITS voice server, then Susu.
rem Paths are saved in .env; see them with:  Start_Susu.bat --paths
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo No .venv here. See docs\RUNNING.md, "One-time setup".
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m kitten.start %*
if errorlevel 1 pause
