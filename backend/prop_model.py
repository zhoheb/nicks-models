import math
import polars as pl
import nflreadpy as nfl
from model_config import LIVE_SEASON
import context_overlay
import player_quality
import law_of_touchdowns
import game_script
import prop_filters

MARKETS = {
    "passing_yards": {"sd_floor": 45.0, "position": "QB"},
    "passing_attempts": {"sd_floor": 5.5, "position": "QB"},
    "passing_completions": {"sd_floor": 4.5, "position": "QB"},
    "passing_tds": {"sd_floor": 0.85, "position": "QB"},
    "passing_interceptions": {"sd_floor": 0.75, "position": "QB"},
    "passing_longest_completion": {"sd_floor": 8.0, "position": "QB"},
    "rushing_yards": {"sd_floor": 18.0, "position": "RB/QB"},
    "rushing_attempts": {"sd_floor": 4.0, "position": "RB/QB"},
    "receiving_yards": {"sd_floor": 17.0, "position": "WR/TE/RB"},
    "receptions": {"sd_floor": 1.7, "position": "WR/TE/RB"},
    "receiving_tds": {"sd_floor": 0.45, "position": "WR/TE/RB"},
    "rushing_tds": {"sd_floor": 0.45, "position": "RB/QB"},
    "targets": {"sd_floor": 2.0, "position": "WR/TE/RB"},
}
ALIASES = {
    "receiving_yards": ["receiving_yards"],
    "receptions": ["receptions"],
    "rushing_yards": ["rushing_yards"],
    "rushing_attempts": ["carries","rushing_attempts"],
    "passing_yards": ["passing_yards"],
    "passing_attempts": ["attempts","passing_attempts"],
    "passing_completions": ["completions","passing_completions"],
    "passing_tds": ["passing_tds"],
    "passing_interceptions": ["interceptions","passing_interceptions"],
    "passing_longest_completion": ["passing_longest","passing_longest_completion","longest_pass"],
    "receiving_tds": ["receiving_tds"],
    "rushing_tds": ["rushing_tds"],
    "targets": ["targets"],
}
USAGE = {
    "targets":["targets"], "target_share":["target_share","target_percentage"],
    "route_participation":["route_participation","route_participation_rate"],
    "routes":["routes","routes_run"], "air_yards":["receiving_air_yards","air_yards"],
    "air_yards_share":["air_yards_share","air_yards_percentage"],
    "carries":["carries","rushing_attempts"], "carry_share":["carry_share","rushing_attempt_share"],
    "snap_share":["snap_share","offense_pct"], "redzone_targets":["redzone_targets","red_zone_targets"],
    "redzone_carries":["redzone_carries","red_zone_carries"], "goal_line_carries":["goal_line_carries"],
}
def _to_pl(x): return x if isinstance(x,pl.DataFrame) else pl.from_pandas(x)
def _col(df,names):
    for n in names:
        if n in df.columns:return n
    return None
def _last(hist,col,default=None):
    if not col or col not in hist.columns:return default
    vals=hist.select(pl.col(col).drop_nulls()).to_series().to_list()
    return vals[-1] if vals else default
def _vals(hist,col,n=8):
    if not col or col not in hist.columns:return []
    return [float(x) for x in hist.select(pl.col(col).cast(pl.Float64,strict=False).drop_nulls()).to_series().to_list()[-n:] if x is not None]
def _mean(xs): return sum(xs)/len(xs) if xs else None
def _sd(xs):
    if len(xs)<2:return None
    m=_mean(xs);return math.sqrt(sum((x-m)**2 for x in xs)/(len(xs)-1))
def _blend(vals):
    """Shrink recent role changes toward a stable season/8-game baseline."""
    if not vals:return None
    l3=_mean(vals[-3:]); l5=_mean(vals[-5:]); l8=_mean(vals[-8:])
    # recent role matters, but no single game dominates
    return .45*l3+.30*l5+.25*l8
def _normal_cdf(x): return .5*(1+math.erf(x/math.sqrt(2)))
def _american_to_prob(o):
    try:o=float(o)
    except:return None
    return 100/(o+100) if o>0 else (-o)/((-o)+100)
def _no_vig(over_odds,under_odds):
    a,b=_american_to_prob(over_odds),_american_to_prob(under_odds)
    if a is None or b is None or a+b==0:return None
    return a/(a+b)
def _market_name(m):
    return {"player_pass_yds":"passing_yards","player_pass_attempts":"passing_attempts",
             "player_pass_tds":"passing_tds","player_pass_interceptions":"passing_interceptions",
            "player_pass_longest_completion":"passing_longest_completion",
            "player_pass_completions":"passing_completions","player_rush_yds":"rushing_yards",
            "player_rush_attempts":"rushing_attempts","player_receptions":"receptions",
            "player_reception_yds":"receiving_yards","player_reception_tds":"receiving_tds","player_rush_tds":"rushing_tds"}.get(m,m)
def _book_lines(odds_payload):
    """Flatten The Odds API event props into best available O/U pairs by player/market/line."""
    rows=[]
    if not odds_payload or not odds_payload.get("ok"):return rows
    data=odds_payload.get("data") or {}
    books=data.get("bookmakers",[]) if isinstance(data,dict) else []
    seen={}
    for b in books:
        book=b.get("title") or b.get("key")
        for market in b.get("markets",[]):
            mk=_market_name(market.get("key"))
            if mk not in MARKETS:continue
            for o in market.get("outcomes",[]):
                player=o.get("description") or o.get("name")
                side=(o.get("name") or "").lower()
                point=o.get("point")
                if not player or point is None or side not in ("over","under"):continue
                k=(player.lower(),mk,float(point))
                rec=seen.setdefault(k,{"player":player,"market":mk,"line":float(point),"books":{}})
                pair=rec["books"].setdefault(book,{})
                pair[side]=o.get("price")
    for rec in seen.values():
        # choose pair with smallest vig / complete O/U
        best=None
        for book,pair in rec["books"].items():
            if "over" not in pair or "under" not in pair:continue
            vig=sum(x for x in [_american_to_prob(pair["over"]),_american_to_prob(pair["under"])] if x is not None)-1
            cand=(abs(vig),book,pair)
            if best is None or cand[0]<best[0]:best=cand
        if best:
            _,book,pair=best
            rows.append({**{k:v for k,v in rec.items() if k!="books"},"book":book,
                         "over_odds":pair["over"],"under_odds":pair["under"],
                         "no_vig_over":_no_vig(pair["over"],pair["under"])})
    return rows

def _fair_american(p):
    if p is None or p<=0 or p>=1:return None
    return round(-100*p/(1-p)) if p>=.5 else round(100*(1-p)/p)
def _decimal(o):
    try:o=float(o)
    except:return None
    return 1+o/100 if o>0 else 1+100/abs(o)
def _ev(p,o):
    d=_decimal(o)
    return None if p is None or d is None else p*(d-1)-(1-p)
def _eligible_position(pos,market):
    pos=str(pos or "").upper()
    if market.startswith("passing"): return pos=="QB"
    if market in ("rushing_yards","rushing_attempts","rushing_tds"): return pos in ("QB","RB","FB")
    if market in ("receiving_yards","receptions","receiving_tds","targets"): return pos in ("RB","FB","WR","TE")
    return True

def _context(player_team, market, game_context, position=None):
    """V5.1 game script: market spread/total first (model as fallback). Trailing teams pass more,
    leading teams run more, higher totals mean more plays. Relative to the team's usual script."""
    try:
        m,adj,reasons=game_script.factor(player_team,market,position,game_context)
        return m,adj,reasons
    except Exception:
        return 1.0,0.0,[]
def _matchup(team, game_context):
    """Return opponent for a team only when that team is on the upcoming slate."""
    if not game_context:
        return None
    g=next((x for x in game_context if x.get("home")==team or x.get("away")==team),None)
    if not g:
        return None
    return g.get("away") if g.get("home")==team else g.get("home")

def _injury_status(player_name, team):
    """Current injury status. V5.3: your overrides + ESPN first, then this week's nflverse report."""
    try:
        import news_injuries as ni
        rows,_=ni.report(); r=rows.get(ni.norm(player_name))
        if r and (not r.get("team") or not team or r["team"]==team) and r.get("status"):
            return r["status"]
    except Exception:
        pass
    try:
        rows=context_overlay._injury_rows(team)
    except Exception:
        return None
    target=str(player_name or "").strip().lower()
    for r in rows:
        name=str(r.get("full_name") or r.get("player_name") or r.get("name") or "").strip().lower()
        if name and (name==target or name in target or target in name):
            return str(r.get("report_status") or r.get("status") or r.get("practice_status") or "").strip() or None
    return None

def _exclude_for_injury(status):
    s=str(status or "").lower()
    return any(k in s for k in ("out","injured reserve","ir","pup","nfi","suspend","doubtful"))

_STATS={}
_MOVES={}
def _norm_name(n):
    try:
        import news_injuries as ni; return ni.norm(n)
    except Exception: return str(n).lower()
def projections(game_context=None, market_payloads=None):
    global _MOVES
    try:
        import news_injuries as ni; _MOVES=ni.roster_moves()
    except Exception: _MOVES={}
    import time
    if _STATS.get("df") is None or time.time()-_STATS.get("at",0)>900:
        try:_STATS.update(df=_to_pl(nfl.load_player_stats([LIVE_SEASON-1,LIVE_SEASON],summary_level="week")),at=time.time())
        except Exception as e:return {"status":"ERROR","message":str(e),"props":[]}
    df=_STATS["df"]
    if df.is_empty():return {"status":"NO_DATA","props":[]}
    pid="player_id" if "player_id" in df.columns else "player_display_name"
    df=df.sort([pid,"season","week"]); current=df.filter(pl.col("season")==LIVE_SEASON); out=[]
    players=current.select(pl.col(pid).drop_nulls().unique()).to_series().to_list()
    slate_opp=law_of_touchdowns.slate_opponents()
    market_rows=[]
    for payload in (market_payloads or []): market_rows.extend(_book_lines(payload))
    skipped=[]
    try:sit_ctx=prop_filters.context(df,LIVE_SEASON)
    except Exception:sit_ctx={"starters":{},"this_week":{},"unsettled":{},"last_week":{},"rows_by_team_week":{}}
    # V6.1: starter/role filter (snap counts) + trained model projections for every starter's next game
    try:
        import prop_role
        role_ctx=prop_role.context(df,LIVE_SEASON)
    except Exception:
        role_ctx=None
    try:
        import prop_sim
        sim_proj=prop_sim.upcoming(LIVE_SEASON); sim_rep=(prop_sim.load() or {}).get("report",{})
    except Exception:
        sim_proj,sim_rep={},{}
    for p in players:
        hist=df.filter(pl.col(pid)==p).sort(["season","week"])
        name=_last(hist,_col(hist,["player_display_name","player_name"]),str(p))
        team=_last(hist,_col(hist,["recent_team","team"]),"")
        team=_MOVES.get(_norm_name(name),team)
        pos=_last(hist,_col(hist,["position","position_group"]),"")
        opponent=_matchup(team,game_context) or slate_opp.get(team)
        # No upcoming matchup means the team is off the current slate (including a bye).
        if (game_context or slate_opp) and not opponent:
            continue
        injury_status=_injury_status(name,team)
        # Remove players who should not be offered as playable props. Questionable stays visible and flagged.
        if _exclude_for_injury(injury_status):
            continue
        moved=_norm_name(name) in _MOVES
        sit_cache={}
        role_cache={}
        usage={}
        for k,aliases in USAGE.items():
            c=_col(hist,aliases); v=_vals(hist,c)
            if v: usage[k]=round(_blend(v),3)
        for market,meta in MARKETS.items():
            if not _eligible_position(pos,market): continue
            c=_col(hist,ALIASES[market]); vals=_vals(hist,c)
            if not vals:continue
            baseline=_blend(vals)
            if baseline is None:continue
            # V5.9: skip players whose situation is new (small sample, QB change, new team, role change).
            kind="rush" if market in prop_filters.RUSH_MARKETS else "other"
            if kind not in sit_cache:
                try:sit_cache[kind]=prop_filters.situation_check(name,team,pos,market,hist,sit_ctx,LIVE_SEASON,moved)
                except Exception:sit_cache[kind]=None
            if sit_cache[kind]:
                skipped.append({"player":name,"team":team,"opponent":opponent,"position":pos,"market":market,"reason":sit_cache[kind]})
                continue
            # V6.1: starters only (snap share), no backups / part-timers / short-term injury fill-ins
            role=None; hist_role=hist
            if role_ctx is not None:
                if kind not in role_cache:
                    try:role_cache[kind]=prop_role.check(name,team,pos,market,hist,LIVE_SEASON,role_ctx)
                    except Exception:role_cache[kind]=None
                role=role_cache[kind]
                if role and not role["ok"]:
                    skipped.append({"player":name,"team":team,"opponent":opponent,"position":pos,"market":market,"reason":role["reason"]})
                    continue
                # only games where he played his normal role (no early exits, no pre-promotion games)
                if role and role.get("normal_weeks"):
                    hist_role=hist.filter((pl.col("season")<LIVE_SEASON)|pl.col("week").is_in(list(role["normal_weeks"])))
                    v2=_vals(hist_role,c)
                    if v2:
                        vals=v2; baseline=_blend(vals)
            factor,ctx_adj,ctx_reasons=_context(team,market,game_context,pos)
            quality_projection,quality_meta=player_quality.estimate(hist_role,market,LIVE_SEASON,baseline)
            # V5.2: player baseline x defense matchup x game script (not just a recent-games average).
            def_mult,def_note,def_rank=(1.0,None,None)
            if market not in ("receiving_tds","rushing_tds","passing_longest_completion"):
                try:def_mult,def_note,def_rank=law_of_touchdowns.defense_matchup(opponent,market,pos)
                except Exception:pass
            # V5.9: whole-defense check (points + yards allowed). Stingy D = no overs, lean under.
            dc=prop_filters.defense_check(opponent,market,df,LIVE_SEASON)
            projection=max(0.0,quality_projection*factor*def_mult*dc["points_mult"])
            law_note=None
            if market in ("receiving_tds","rushing_tds"):
                law_mult,law_note=law_of_touchdowns.prop_adjustment(name,team,market)
                projection*=law_mult
            sd=max(meta["sd_floor"],_sd(vals) or meta["sd_floor"])
            # V6.1: trained model (pace, pressure, role shares, spread/total, rest) blended by its backtest,
            # forecast weather, then 10,000 simulated games -> chance of clearing any line
            extra={"role":None,"sim_q":None,"model_projection":None,"model_weight":0.0}
            if role_ctx is not None:
                try:
                    envm=prop_role.env_multiplier(team,opponent,market,pos,df,LIVE_SEASON)
                    ml=sim_proj.get((_norm_name(name),team,market))
                    w=(sim_rep.get(market) or {}).get("blend",0.0) if ml is not None else 0.0
                    old=projection*envm["matchup"]
                    projection=max(0.0,((w*ml if ml is not None else 0.0)+(1-w)*old)*envm["weather"])
                    q=prop_sim.quantiles(market,projection) if market in prop_sim.MARKETS else None
                    if q:sd=max(meta["sd_floor"]*.5,(q[84]-q[16])/2)
                    extra={"role":(role or {}).get("role"),"snap_share_l3":(role or {}).get("snap_l3"),
                           "carry_share_l3":(role or {}).get("carry_share_l3"),"sim_q":q,
                           "model_projection":None if ml is None else round(ml,1),"model_weight":w,
                           "old_projection":round(old,1),"env_notes":envm["notes"],"weather":envm["wx"]}
                except Exception as e:
                    extra={"role":(role or {}).get("role"),"sim_q":None,"model_error":str(e)[:120]}
            evidence=[]
            if injury_status and "question" in injury_status.lower(): evidence.append(f"INJURY RISK: {injury_status}")
            if len(vals)>=5:evidence.append(f"{len(vals)} recent games in baseline")
            for n_ in reversed(extra.get("env_notes") or []):evidence.insert(0,n_)
            if extra.get("model_projection") is not None:
                evidence.insert(0,f"Trained model {extra['model_projection']:.1f}, old projection {extra['old_projection']:.1f} ({extra['model_weight']:.0%} model)")
            if extra.get("snap_share_l3") is not None:
                evidence.insert(0,f"{extra['role']}: {extra['snap_share_l3']:.0%} of snaps last 3 games"+
                                (f", {extra['carry_share_l3']:.0%} of RB carries" if extra.get('carry_share_l3') is not None else ""))
            if def_note:evidence.insert(0,def_note)
            if dc.get("note"):evidence.insert(0,("NO OVERS: " if dc["tier"] in ("ELITE","STINGY") else "")+dc["note"])
            if ctx_reasons:evidence.insert(1 if def_note else 0,"Game script: "+ctx_reasons[0])
            if law_note:evidence.insert(0,law_note)
            # Usage evidence only when the feed actually contains it.
            if market in ("receiving_yards","receptions"):
                for k in ("target_share","targets","route_participation","routes","air_yards_share"):
                    if k in usage:evidence.append(f"{k.replace('_',' ')} {usage[k]}")
            if market.startswith("rushing"):
                for k in ("carry_share","carries","snap_share","goal_line_carries"):
                    if k in usage:evidence.append(f"{k.replace('_',' ')} {usage[k]}")
            if market.startswith("passing"):
                att=_vals(hist,_col(hist,ALIASES["passing_attempts"]))
                if att:evidence.append(f"blended pass attempts {_blend(att):.1f}")
            matches=[r for r in market_rows if r["player"].lower()==str(name).lower() and r["market"]==market]
            if matches:
                # closest line to projection avoids cherry-picking alt lines
                r=min(matches,key=lambda x:abs(x["line"]-projection))
                z=(r["line"]-projection)/sd
                over_prob=prop_sim.prob_over(extra["sim_q"],r["line"]) if extra.get("sim_q") else player_quality.probability_over(market,r["line"],projection,sd)
                market_prob=r.get("no_vig_over")
                edge=over_prob-market_prob if market_prob is not None else None
                out.append({"player":name,"team":team,"opponent":opponent,"matchup":f"{team} vs {opponent}" if opponent else None,"injury_status":injury_status,"position":pos,"market":market,
                    "projection":round(projection,1),"median":round(projection,1),"sd":round(sd,1),
                    "line":r["line"],"book":r["book"],"over_odds":r["over_odds"],"under_odds":r["under_odds"],
                    "over_probability":round(over_prob,4),"under_probability":round(1-over_prob,4),
                    "fair_over_odds":_fair_american(over_prob),"fair_under_odds":_fair_american(1-over_prob),
                    "over_ev":round(_ev(over_prob,r.get("over_odds")),4) if _ev(over_prob,r.get("over_odds")) is not None else None,
                    "under_ev":round(_ev(1-over_prob,r.get("under_odds")),4) if _ev(1-over_prob,r.get("under_odds")) is not None else None,
                    "no_vig_market_over":round(market_prob,4) if market_prob is not None else None,
                    "edge":round(edge,4) if edge is not None else None,
                    "quality":quality_meta,"usage":usage,"context_adjustment_pct":round(ctx_adj*100,1),
                    "baseline":round(quality_projection,1),"defense_factor":round(def_mult,3),"defense_rank":def_rank,"defense_tier":dc["tier"],"defense_note":dc.get("note"),"points_factor":dc["points_mult"],"script_factor":round(factor,3),
                    "evidence":evidence[:6],"evidence_quality":"MEDIUM" if len(vals)>=5 else "LOW",
                    "status":"OPPORTUNITY_PRIOR_SHRUNK",**extra})
            else:
                out.append({"player":name,"team":team,"opponent":opponent,"matchup":f"{team} vs {opponent}" if opponent else None,"injury_status":injury_status,"position":pos,"market":market,
                    "projection":round(projection,1),"median":round(projection,1),"sd":round(sd,1),
                    "line":None,"over_probability":None,"under_probability":None,"edge":None,
                    "quality":quality_meta,"usage":usage,"context_adjustment_pct":round(ctx_adj*100,1),
                    "baseline":round(quality_projection,1),"defense_factor":round(def_mult,3),"defense_rank":def_rank,"defense_tier":dc["tier"],"defense_note":dc.get("note"),"points_factor":dc["points_mult"],"script_factor":round(factor,3),
                    "evidence":evidence[:6],"evidence_quality":"MEDIUM" if len(vals)>=5 else "LOW",
                    "status":"WAITING_MARKET_LINE",**extra})
    # Market-calibrated edges first; otherwise balanced player/market feed.
    prop_filters.remember(skipped)
    out.sort(key=lambda x:(x.get("edge") is not None, abs(x.get("edge") or 0), x.get("projection") or 0),reverse=True)
    return {"status":"PROP_ENGINE_V5_9","props":out,"skipped":skipped,
            "method":"opportunity x prior-shrunk efficiency + conservative game context + distributional over/under estimates",
            "limitations":["free nflverse weekly feed may not expose routes/snap/target-share fields for every player",
                           "position-specific coverage/front grades and automated injury/depth-chart adjustments require additional historical feeds",
                           "probabilities are uncalibrated estimates until walk-forward backtesting; Poisson TD approximation assumes independent scoring events"]}
