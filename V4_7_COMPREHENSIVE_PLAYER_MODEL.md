# NFL Edge V4.7 — Comprehensive Player Projection / Selection Engine

Implemented:
- Position-aware projections for every supported player/stat found in nflverse weekly player data.
- QB: pass yards, attempts, completions, TDs, interceptions, longest completion when available, rush yards/attempts/TDs.
- RB/FB: rush yards/attempts/TDs, receptions/receiving yards/receiving TDs/targets when available.
- WR/TE: receptions/receiving yards/receiving TDs/targets when available.
- L3/L5/L8 weighted baseline, empirical variance with market-specific floors, game total/script context, usage evidence when columns exist.
- Model Over/Under probability from the player's modeled distribution at each verified market line.
- Fair American odds.
- Expected value when a verified sportsbook price exists.
- Evidence/role/variance strength scoring and A/B/C tiers.
- Comprehensive Player Props tables plus Best Prop Edges.
- Live paired sportsbook markets take priority. The verified local fallback is used only when live lines are unavailable.
- Missing prices are never invented and cannot create fake EV.

Important limitations:
- This release projects every *supported* stat exposed by the installed nflverse player-stat schema; it cannot manufacture route, snap, injury, or matchup fields that are absent.
- TDs and longest-play props are intrinsically high variance; the UI scores their variance accordingly.
- Current fallback lines are a small verified subset, so projections can exist without a sportsbook comparison.
- A projection edge without a verified price is not an EV-qualified bet.
