# Average Joe NFL Edge Model

An NFL betting model: game spreads/totals/moneylines, a market-first Betting Board, player props, Law of Touchdowns matchups, receiver matchup fit, player unders and first-quarter lines.

**Live view-only dashboard:** https://zhoheb.github.io/nfl-edge-model/

The site in `docs/` is a saved snapshot of the dashboard (static JSON, buttons that change things are off). The model itself runs locally in Python.

## Run it yourself

```bash
cd backend
python3 -m venv ../.venv && source ../.venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then put your own The Odds API key in .env
python build_all.py
python app.py          # opens http://127.0.0.1:8765
```

Odds API credits are only spent by the manual update scripts (`update_odds.py`, `update_week_extras.py`); the dashboard reads the saved cache.

## Layout

- `backend/` Python model, API server and update scripts
- `*.html, *.js, *.css` dashboard frontend
- `data/` hand-kept inputs (starting QBs, roster moves, injury overrides)
- `week_updates/` weekly injury/status override files
- `docs/` the GitHub Pages snapshot

Not betting advice. For entertainment.
