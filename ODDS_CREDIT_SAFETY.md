# Odds API credit-safe mode

The website, browser refreshes, backend endpoints, and model builds NEVER request the paid Odds API. They read disk cache in `data/odds_cache/` only. The cache persists across restarts.

1. Put your newly rotated API key in `backend/.env` as `ODDS_API_KEY=...` (do not share the file).
2. From the project root, with your virtual environment active, run `python backend/update_odds.py` for one **manual** featured-games update. Confirm by typing YES. This can spend credits.
3. Player props are **not automatically fetched**. To update one game, use `python backend/update_odds.py --props EVENT_ID` (may cost many credits). The optional `--events` call obtains event IDs; event IDs can also be read from the cached featured-game odds response.
4. A 60-minute per-market cooldown prevents repeated requests, even after restarting the server.
5. Dashboard Refresh does not refresh sportsbook odds. Cached prices may be stale; check `fetched_at`/`cached_at` before betting.
6. API costs depend on markets, regions, and bookmakers. Check the provider's dashboard and `last_cost` after a request. No monthly cap is assumed.
