from pathlib import Path
import json
import context_overlay
ROOT=Path(__file__).resolve().parent.parent
FILE=ROOT/"data"/"availability_overrides.json"

def _load():
    if not FILE.exists():return {}
    try:return json.loads(FILE.read_text())
    except Exception:return {}

def apply(game):
    g=context_overlay.apply(game)
    raw=float(g["fair_home_spread"]);cfg=_load().get(g.get("game_id"),{})
    qb=float(cfg.get("qb_home_margin_points",0) or 0);other=float(cfg.get("other_home_margin_points",0) or 0)
    adjusted=round(-((-raw)+qb+other),1)
    g.update({"raw_fair_home_spread":raw,"adjusted_fair_home_spread":adjusted,
      "qb_home_margin_points":qb,"other_home_margin_points":other,
      "availability_status":"ADJUSTED" if (qb or other) else "NO_MANUAL_ADJUSTMENT",
      "availability_note":cfg.get("note","")})
    return g

def apply_all(payload):
    p=dict(payload);p["games"]=[apply(g) for g in payload.get("games",[])];return p
