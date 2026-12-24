from datetime import datetime, date
from pathlib import Path
import json, math, time
import polars as pl
import nflreadpy as nfl
from model_config import LIVE_SEASON

_CACHE={"at":0,"schedule":None,"injuries":None}
TTL=900


def _pl(x): return x if isinstance(x,pl.DataFrame) else pl.from_pandas(x)

def _schedule():
    now=time.time()
    if _CACHE["schedule"] is None or now-_CACHE["at"]>TTL:
        _CACHE["schedule"]=_pl(nfl.load_schedules([LIVE_SEASON])); _CACHE["at"]=now
    return _CACHE["schedule"]

def _injuries():
    """Best-effort nflverse injury feed. Failure never blocks predictions."""
    now=time.time()
    if _CACHE["injuries"] is not None and now-_CACHE["at"]<=TTL:return _CACHE["injuries"]
    try:
        loader=getattr(nfl,"load_injuries",None)
        if loader is None:return None
        x=_pl(loader([LIVE_SEASON])); _CACHE["injuries"]=x; return x
    except Exception:
        return None

def _is_primetime(r):
    try:
        d=datetime.fromisoformat(str(r.get("gameday"))).weekday() # Mon=0 Thu=3 Sun=6
        t=str(r.get("gametime") or "00:00"); hour=int(t.split(":")[0])
        return (d in (0,3) and hour>=19) or (d==6 and hour>=19)
    except Exception:return False

def _team_history(team, before_week):
    s=_schedule()
    if "home_score" not in s.columns:return []
    rows=s.filter((pl.col("week")<before_week)&pl.col("home_score").is_not_null()&((pl.col("home_team")==team)|(pl.col("away_team")==team))).sort("week").to_dicts()
    out=[]
    for r in rows:
        home=r.get("home_team")==team
        ts=r.get("home_score") if home else r.get("away_score"); os=r.get("away_score") if home else r.get("home_score")
        if ts is None or os is None:continue
        out.append({"win":float(ts>os),"prime":_is_primetime(r)})
    return out

def _injury_rows(team):
    """This week's injury report for one team (V5.3: only the team's latest report week, not every week of the season)."""
    x=_injuries()
    if x is None or x.is_empty():return []
    teamcol=next((c for c in ("team","team_abbr","club") if c in x.columns),None)
    if not teamcol:return []
    try:
        t=x.filter(pl.col(teamcol)==team)
        if "week" in t.columns and not t.is_empty():
            t=t.filter(pl.col("week")==t["week"].max())
        return t.to_dicts()
    except Exception:return []

QB_FILE=Path(__file__).resolve().parent.parent/"data"/"starting_qbs.json"

def starting_qbs():
    """data/starting_qbs.json: {"SEA": {"starter": "Drew Lock", "replaces": "Sam Darnold", "points_worse": 2.5, "until": "2026-11-09"}}.
    Entries past their "until" date are ignored."""
    if not QB_FILE.exists():return {}
    try:raw=json.loads(QB_FILE.read_text())
    except Exception:return {}
    today=date.today().isoformat(); out={}
    for team,v in raw.items():
        if team.startswith("_") or not isinstance(v,dict) or not v.get("starter"):continue
        if v.get("until") and str(v["until"])<today:continue
        out[team.upper()]=v
    return out

def _qb_change(team):
    v=starting_qbs().get(team)
    if not v:return 0.0,None
    pts=float(v.get("points_worse") or 0)
    note=f"{team} QB {v['starter']} starts" + (f" for {v['replaces']}" if v.get("replaces") else "") + f" (-{pts:.1f})"
    return pts,note

def _injury_impact(team):
    # Conservative point-value overlay; current injury data is not part of historical coefficient training.
    weights={"QB":3.0,"OT":0.45,"T":0.45,"OG":0.30,"G":0.30,"C":0.35,"WR":0.30,"TE":0.25,"RB":0.15,
             "CB":0.30,"S":0.25,"LB":0.25,"DE":0.30,"EDGE":0.30,"DT":0.20,"DL":0.20}
    status_mult={"out":1.0,"ir":1.0,"injured reserve":1.0,"doubtful":0.65,"questionable":0.25,"limited":0.15}
    loss=0.0; notes=[]
    for r in _injury_rows(team):
        pos=str(r.get("position") or r.get("pos") or "").upper()
        if pos=="QB":continue  # V5.3: QB changes come from data/starting_qbs.json (the feed can't tell a starter from a backup)
        status=str(r.get("report_status") or r.get("status") or r.get("practice_status") or "").lower()
        mult=next((v for k,v in status_mult.items() if k in status),0.0)
        w=weights.get(pos,0.12)
        if mult<=0:continue
        pts=w*mult; loss+=pts
        name=r.get("full_name") or r.get("player_name") or r.get("name") or pos
        notes.append(f"{team} {name} {status} (-{pts:.2f})")
    loss=min(loss,4.5)
    qb,qn=_qb_change(team)
    if qn:notes.insert(0,qn)
    return loss+qb,notes[:6]

def apply(game):
    g=dict(game); home,away=g.get("home"),g.get("away"); week=int(g.get("week") or 99)
    # margin is home minus away; fair home spread is negative margin.
    base_margin=-float(g.get("fair_home_spread") or 0)
    adj=0.0; reasons=[]

    # Bye/rest: schedule rest is already a trained V4.8 feature. We report it here rather than double-count it.
    try:
        sch=_schedule(); rr=sch.filter(pl.col("game_id")==g.get("game_id")).to_dicts()
        if rr:
            r=rr[0]; hr=r.get("home_rest"); ar=r.get("away_rest")
            if hr is not None or ar is not None:
                reasons.append(f"Rest already in base model: {home} {hr}d / {away} {ar}d")
            if hr is not None and float(hr)>=13: reasons.append(f"{home} coming off bye/extended rest")
            if ar is not None and float(ar)>=13: reasons.append(f"{away} coming off bye/extended rest")
    except Exception:pass

    hh=_team_history(home,week); ah=_team_history(away,week)
    # Recent form: small overlay, capped. Efficiency form is already in base model; W-L adds situational context only.
    def rate(rows,n):
        x=rows[-n:]; return sum(z["win"] for z in x)/len(x) if x else .5
    h5,a5=rate(hh,5),rate(ah,5)
    recent=max(-0.45,min(0.45,(h5-a5)*0.75)); adj+=recent
    reasons.append(f"Last-5 record context: {home} {h5:.0%} / {away} {a5:.0%} ({recent:+.2f} home pts)")

    # Primetime only affects a primetime matchup; shrink heavily toward zero for small samples.
    try:
        rr=_schedule().filter(pl.col("game_id")==g.get("game_id")).to_dicts(); upcoming_prime=bool(rr and _is_primetime(rr[0]))
    except Exception: upcoming_prime=False
    if upcoming_prime:
        hp=[z for z in hh if z["prime"]]; ap=[z for z in ah if z["prime"]]
        hr=sum(z["win"] for z in hp)/len(hp) if hp else .5; ar=sum(z["win"] for z in ap)/len(ap) if ap else .5
        reliability=min(len(hp),len(ap))/(min(len(hp),len(ap))+8) if hp and ap else 0
        prime=max(-0.35,min(0.35,(hr-ar)*0.70*reliability)); adj+=prime
        reasons.append(f"Primetime record: {home} {sum(z['win'] for z in hp):.0f}-{len(hp)-sum(z['win'] for z in hp):.0f}, {away} {sum(z['win'] for z in ap):.0f}-{len(ap)-sum(z['win'] for z in ap):.0f} ({prime:+.2f} home pts)")

    hl,hn=_injury_impact(home); al,an=_injury_impact(away)
    inj=al-hl; adj+=inj
    if hn or an: reasons.append(f"Injury adjustment {inj:+.2f} home pts"); reasons.extend(hn[:3]+an[:3])
    else: reasons.append("Automatic injury feed unavailable/empty; no injury points applied")

    final_margin=base_margin+adj
    total=float(g.get("projected_total") or 0)
    hp=(total+final_margin)/2; ap=(total-final_margin)/2
    # Smooth probability adjustment from margin shift; preserve base probability when context=0.
    base_wp=float(g.get("home_win_prob") or .5)
    logit=math.log(max(.001,min(.999,base_wp))/(1-max(.001,min(.999,base_wp))))
    wp=1/(1+math.exp(-(logit+adj*0.11)))
    g.update({
        "base_fair_home_spread":round(-base_margin,1),"context_adjustment_home_points":round(adj,2),
        "fair_home_spread":round(-final_margin,1),"home_win_prob":round(wp,4),
        "projected_home":round(hp,1),"projected_away":round(ap,1),
        "context_reasons":reasons,"context_status":"APPLIED",
        "injury_feed_status":"LIVE" if _injuries() is not None else "UNAVAILABLE"
    })
    return g

def apply_all(payload):
    p=dict(payload); p["games"]=[apply(g) for g in payload.get("games",[])]; return p
