# Setup on your laptop
1. Install Python 3.11 or newer (Windows: tick "Add Python to PATH").
2. Unzip the project.
3. Windows: double-click `scripts\setup.bat`. Mac/Linux: `bash scripts/setup.sh`
4. In Upstox Developer Apps > Analytics, create an Analytics Token.
5. Open `.env`, paste it after `UPSTOX_TOKEN=`, save. Never share this file.
6. Windows: `scripts\run.bat`. Mac/Linux: `.venv/bin/python -m streamlit run app.py`
7. Browser opens at http://localhost:8501. Keep the laptop awake in market hours.

## First checks
- Dashboard shows India VIX (outside market hours it says Stale).
- Run the Backtest tab. Add RBI, Fed, election dates and NSE holidays to `events.csv`, then restart.
- Open the System page: all checks should be green except the optional ones.
