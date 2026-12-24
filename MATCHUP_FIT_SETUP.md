# Receiver Matchup Fit — V4.8 additive upgrade

This builds on the Coverage Intelligence version. It preserves existing odds, historical model, player quality, and Underdog Lab. No paid API requests are added.

## Required data in data/
- `coverage_player_splits.csv`: `player,team,season,coverage,routes,targets,yards,source` plus optional `receptions` for catch rate. Two rows per player/season: man and zone.
- `coverage_team_rates.csv`: `team,season,zone_rate,man_rate,coverage_snaps,source` plus optional `blitz_rate`. Rates as decimals.

## Optional alignment data
- `receiver_alignment.csv`: `player,team,season,slot_route_share,outside_route_share,source`
- `defense_alignment.csv`: `team,season,slot_yprr_allowed,outside_yprr_allowed,source`

Without actual sourced charting, the endpoint reports missing data, not fabricated metrics. The tab lists possible receiver-defense combinations for diagnostics; it does not claim they are scheduled games. Coverage weighted YPRR is descriptive, not a validated receiving-yard projection. This upgrade does not yet change Best Bets or rank betting edges. Backtesting and a schedule-aware integration are needed before that.

Launch `python3 backend/app.py`, open `http://127.0.0.1:8765` and select Receiver Matchup Fit, or open `/api/matchup-fit`.
