@echo off
cd /d "%~dp0"
where py >nul 2>&1 && (set PY=py -3) || (set PY=python)
if not exist .venv (
  %PY% -m venv .venv
)
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python bot.py
pause
