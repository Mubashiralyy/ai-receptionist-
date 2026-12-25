@echo off
cd /d "%~dp0"
".venv-voice\Scripts\python.exe" -m voice_agent.configure_deepgram
pause
