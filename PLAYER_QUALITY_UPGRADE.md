# V4.8 Player Quality Upgrade

This build extends V4.8 Underdog Lab. It does not replace the existing website, API integrations, trained game models, or prop-cache readers.

## Changes
- `backend/player_quality.py` calculates player projections as expected opportunities times efficiency, with previous-season efficiency used as a stabilizing prior when available.
- Recent opportunity receives some weight; recent yards and touchdowns do not independently raise skill ratings.
- Count outcomes receive continuity correction; touchdown markets use a Poisson count approximation.
- Every supported projection includes `quality` metadata: `quality_tier`, `quality_score` (sample/role reliability, **not intrinsic player talent**), opportunity and efficiency decomposition, and data-quality reasons.
- Missing opportunity data falls back to existing historical projection, labeled UNVERIFIED.
- All cached sportsbook odds remain separate; no Odds API requests are introduced.

## Known limits
- This is an engineering upgrade, not a fitted or walk-forward validated player model. Reliability score is heuristic, not a calibrated probability.
- Passing attempts, rushing attempts, and markets without an opportunity denominator retain the original baseline.
- Routes, snaps, pressure, coverage, weather, and confirmed depth-chart updates are not synthesized when absent. TDs use a simplifying Poisson approximation.
- The existing frontend is unchanged. The `/api/all-player-predictions` response includes the new `quality` metadata for future UI filtering.
- The model is not proven profitable. Evaluate by season and kickoff time with strict historical data cutoffs before wagering.

## Installation
1. Extract this ZIP into Downloads.
2. Copy `backend/.env` from your existing working V4.8 folder into this folder. Do not share the key.
3. Copy existing `data/odds_cache` and `data/models` directories if present. Do not run paid odds updater again.
4. `cd ~/Downloads/nfl_edge_model_v4_8_player_quality`
5. `python3 -m venv .venv && source .venv/bin/activate && python3 -m pip install -r backend/requirements.txt`
6. `python3 backend/app.py`
7. Visit http://127.0.0.1:8765/api/all-player-predictions to inspect `quality` metadata.
