# V4.8 Coverage Matchup Intelligence (additive)

This upgrade adds a **read-only** `/api/coverage-matchups` endpoint. It does not request paid odds or change the existing trained model or Best Bets algorithm. Coverage analysis is unavailable until properly sourced data is supplied.

Place these two CSVs in `data/`:

`coverage_player_splits.csv`: `player,team,season,coverage,routes,targets,yards,source`

Each player needs separate `zone` and `man` rows for the same season. `routes` is the number of routes against that coverage; `yards` and `targets` must be attributed to those routes.

`coverage_team_rates.csv`: `team,season,zone_rate,man_rate,coverage_snaps,source`

Use decimal rates (e.g. 0.70), not percentages (70). Coverage rates must refer to comparable coverage classifications and season. `source` should identify a traceable licensed or publicly available dataset and its snapshot date. The engine refuses to compute a matchup with fewer than 30 routes per coverage for the player or fewer than 100 charted snaps for the defense.

The endpoint displays descriptive coverage-weighted YPRR and targets per route, *not* betting probabilities or verified upcoming opponents. It deliberately does not invent charted coverage statistics from nflverse weekly data. To make Puka-vs-Buffalo a real projection, source both player route splits and Bills coverage rates, match the correct opponent and date, and validate against historical games.

Restart `python3 backend/app.py`, then open `http://127.0.0.1:8765/api/coverage-matchups`.

Do not confuse this endpoint with an integrated, backtested prop ranking. The existing Best Bets engine is unchanged.
