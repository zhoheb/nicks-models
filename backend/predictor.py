from pathlib import Path
import time
import joblib, numpy as np, polars as pl
import nflreadpy as nfl
from model_config import MODEL_DIR, LIVE_SEASON
from historical import build_team_game_efficiency, add_results_context

ROOT=Path(__file__).resolve().parent.parent
WINDOWS=(3,5,8)
_CACHE={"at":0,"teamgames":None}
CACHE_SECONDS=900

def live_data_status():
    """Describe the actual freshness of the live football feature cache."""
    tg=_team_games()
    latest_week=None
    latest_season=LIVE_SEASON
    if tg is not None and tg.height:
        try: latest_week=int(tg.select(pl.col("week").max()).item())
        except Exception: latest_week=None
    return {
        "season": latest_season,
        "latest_completed_week_in_features": latest_week,
        "feature_cache_refreshed_at_epoch": _CACHE.get("at",0),
        "feature_cache_ttl_seconds": CACHE_SECONDS,
        "feature_source":"nflverse play-by-play",
        "auto_refresh":True
    }

def load_bundle():
    p=ROOT/MODEL_DIR/"football.joblib"
    return joblib.load(p) if p.exists() else None

def _pl(x):
    return x if isinstance(x,pl.DataFrame) else pl.from_pandas(x)

def _schedule():
    return _pl(nfl.load_schedules([LIVE_SEASON]))

def _team_games():
    now=time.time()
    if _CACHE["teamgames"] is None or now-_CACHE["at"]>CACHE_SECONDS:
        # IMPORTANT: live inference uses the SAME PBP efficiency source as training.
        tg=build_team_game_efficiency([LIVE_SEASON])
        tg=add_results_context(tg,[LIVE_SEASON]).sort(["team","week"])
        _CACHE.update(at=now,teamgames=tg)
    return _CACHE["teamgames"]

def _pregame_team_features(team_rows, model_features):
    """Construct season/L3/L5/L8 values from completed PBP team-games."""
    ans={}
    base=set()
    for f in model_features:
        if not f.startswith("diff_") or f=="diff_rest":
            continue
        x=f.removeprefix("diff_")
        for suffix in ("_l3","_l5","_l8","_season"):
            if x.endswith(suffix):
                base.add(x[:-len(suffix)])
                break
    for stat in base:
        if stat not in team_rows.columns:
            continue
        vals=[]
        for x in team_rows[stat].drop_nulls().to_list():
            try: vals.append(float(x))
            except (TypeError,ValueError): pass
        if not vals:
            continue
        ans[f"{stat}_season"]=sum(vals)/len(vals)
        for w in WINDOWS:
            v=vals[-w:]
            ans[f"{stat}_l{w}"]=sum(v)/len(v)
    return ans

_WX = {}
def _forecast(r):
    """V6.2: kickoff forecast for an upcoming outdoor game ({'wind_mph','temp_f'}), {} for domes or if unavailable."""
    gid = r.get('game_id')
    if r.get('home_score') is not None or not gid:
        return {}
    if gid not in _WX:
        try:
            import prop_role
            wx = prop_role.weather(r.get('home_team'), LIVE_SEASON) or {}
            same = (wx.get('game') or {}).get('game_id') == gid
            _WX[gid] = wx if (same and wx.get('outdoor')) else {}
        except Exception:
            _WX[gid] = {}
    return _WX[gid]

def _row_for_game(r, tg, feats):
    home,away=r.get("home_team"),r.get("away_team")
    week=r.get("week")
    ht=tg.filter((pl.col("team")==home)&(pl.col("week")<week))
    at=tg.filter((pl.col("team")==away)&(pl.col("week")<week))
    hf=_pregame_team_features(ht,feats); af=_pregame_team_features(at,feats)
    row=[]; missing=[]
    for f in feats:
        if f=="diff_rest":
            hv,av=r.get("home_rest"),r.get("away_rest")
            if hv is None or av is None: row.append(np.nan); missing.append(f)
            else: row.append(float(hv)-float(av))
        elif f=="weather_wind":
            v=r.get("wind")
            if v is None: v=_forecast(r).get("wind_mph")  # V6.2 forecast
            row.append(np.nan if v is None else float(v)); missing += [f] if v is None else []
        elif f=="weather_temp":
            v=r.get("temp")
            if v is None: v=_forecast(r).get("temp_f")  # V6.2 forecast
            row.append(np.nan if v is None else float(v)); missing += [f] if v is None else []
        elif f.startswith("diff_"):
            raw=f.removeprefix("diff_")
            hv,av=hf.get(raw),af.get(raw)
            if hv is None or av is None: row.append(np.nan); missing.append(f)
            else: row.append(hv-av)
        else:
            row.append(np.nan); missing.append(f)
    return np.array([row],dtype=float),missing

def current_predictions(schedule_odds=None):
    b=load_bundle()
    if not b:return {"status":"UNTRAINED","games":[]}
    feats=b["features"]
    sch=_schedule()
    if "home_score" in sch.columns:
        sch=sch.filter(pl.col("home_score").is_null())
    tg=_team_games()
    out=[]
    for r in sch.sort(["week","gameday"]).to_dicts():
        x,missing=_row_for_game(r,tg,feats)
        margin=float(b["margin"].predict(x)[0]); total=float(b["total"].predict(x)[0])
        hp=(total+margin)/2; ap=(total-margin)/2
        wp=float(b["win"].predict_proba(x)[0,1])
        out.append({
          "game_id":r.get("game_id"),"date":str(r.get("gameday")),"time":str(r.get("gametime")),
          "week":r.get("week"),"away":r.get("away_team"),"home":r.get("home_team"),
          "fair_home_spread":round(-margin,1),"home_win_prob":round(wp,4),
          "projected_total":round(total,1),"projected_home":round(hp,1),"projected_away":round(ap,1),
          "features_available":len(feats)-len(missing),"features_total":len(feats),
          "missing_features":missing[:12],"model_version":b.get("version","4.1")
        })
    return {"status":"TRAINED","metrics":b["metrics"],"games":out}
