@echo off
setlocal
cd /d "%~dp0"
title Aim Coach
set PY=
where py >nul 2>nul && set PY=py -3
if "%PY%"=="" (where python >nul 2>nul && set PY=python)
if "%PY%"=="" (
  echo Python was not found. Install Python 3.11 or newer from python.org ^(tick "Add python.exe to PATH"^).
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo First run: setting things up (needs internet, about a minute)...
  %PY% -m venv .venv || goto :fail
  call ".venv\Scripts\activate.bat"
  python -m pip install -r requirements.txt || goto :fail
) else (
  call ".venv\Scripts\activate.bat"
)
python run_game.py
exit /b 0
:fail
echo Setup failed. Send a screenshot of this window to the team.
pause
exit /b 1
