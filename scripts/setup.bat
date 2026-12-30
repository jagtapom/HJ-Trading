@echo off
cd /d "%~dp0.."
python -m venv .venv || exit /b 1
.venv\Scripts\python -m pip install -r requirements.txt || exit /b 1
if not exist .env copy .env.example .env
.venv\Scripts\python -m unittest
pause
