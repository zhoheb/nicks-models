NFL EDGE V3.2 LIVE TEST

Changes:
- Raw trained football prediction remains untouched.
- Separate QB/injury availability overlay.
- Fixed player-projection Polars 500 error.
- Added /api/adjusted-predictions.

No tonight-specific QB value is hard-coded. The adjustment file starts empty so the test remains honest.

Run:
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
python backend/build_all.py
python backend/app.py

Check:
http://127.0.0.1:8765/api/adjusted-predictions
http://127.0.0.1:8765/api/prop-projections
http://127.0.0.1:8765

Optional availability file: data/availability_overrides.json
Example:
{
  "2026_03_PHI_CHI": {
    "qb_home_margin_points": -3.0,
    "other_home_margin_points": 0.0,
    "note": "Document the source/reason here"
  }
}
Positive home-margin points help the home team; negative points hurt it.
