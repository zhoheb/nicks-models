import math
TEAM = {
"ARI":"Arizona Cardinals","ATL":"Atlanta Falcons","BAL":"Baltimore Ravens","BUF":"Buffalo Bills",
"CAR":"Carolina Panthers","CHI":"Chicago Bears","CIN":"Cincinnati Bengals","CLE":"Cleveland Browns",
"DAL":"Dallas Cowboys","DEN":"Denver Broncos","DET":"Detroit Lions","GB":"Green Bay Packers",
"HOU":"Houston Texans","IND":"Indianapolis Colts","JAX":"Jacksonville Jaguars","KC":"Kansas City Chiefs",
"LV":"Las Vegas Raiders","LAC":"Los Angeles Chargers","LA":"Los Angeles Rams","LAR":"Los Angeles Rams",
"MIA":"Miami Dolphins","MIN":"Minnesota Vikings","NE":"New England Patriots","NO":"New Orleans Saints",
"NYG":"New York Giants","NYJ":"New York Jets","PHI":"Philadelphia Eagles","PIT":"Pittsburgh Steelers",
"SEA":"Seattle Seahawks","SF":"San Francisco 49ers","TB":"Tampa Bay Buccaneers","TEN":"Tennessee Titans",
"WAS":"Washington Commanders","WSH":"Washington Commanders"
}
def _norm(x): return TEAM.get(x,x)
def _clip(x,lo=0,hi=100): return max(lo,min(hi,float(x)))
def _american_prob(o):
    try:o=float(o)
    except:return None
    return 100/(o+100) if o>0 else -o/(-o+100)
def _no_vig(a,b):
    x,y=_american_prob(a),_american_prob(b)
    return x/(x+y) if x is not None and y is not None and x+y else None
def _closest_event(g, events):
    h,a=_norm(g.get("home")),_norm(g.get("away"))
    return next((e for e in events if e.get("home_team")==h and e.get("away_team")==a),None)
def _markets(event):
    rows={}
    for book in event.get("bookmakers",[]):
        for m in book.get("markets",[]):
            rows.setdefault(m.get("key"),[]).append((book.get("title") or book.get("key"),m))
    return rows
def _best_pair(markets,key,names):
    best=None
    for book,m in markets.get(key,[]):
        os=m.get("outcomes",[]); got={o.get("name"):o for o in os}
        if all(n in got for n in names) and best is None: best=(book,[got[n] for n in names])
    return best
def _label(score):
    if score>=80:return "STRONG"
    if score>=65:return "MODERATE"
    return "WEAKER"
def _variance_profile(p):
    market=str(p.get("market") or "")
    proj=float(p.get("projection") or 0)
    sd=float(p.get("sd") or 0)
    cv=(sd/proj) if proj>0 else 1.0
    # Market-type prior prevents TDs from looking "safe" just because a short history was quiet.
    high_variance=market.endswith("_tds") or "longest" in market
    if high_variance:return 25,"HIGH"
    if cv<=.18:return 90,"LOW"
    if cv<=.32:return 72,"LOW-MODERATE"
    if cv<=.50:return 52,"MODERATE"
    return 30,"HIGH"

def _role_certainty(p):
    u=p.get("usage") or {}
    market=str(p.get("market") or "")
    if market.startswith("receiv") or market=="receptions":
        keys=["route_participation","routes","target_share","targets","air_yards_share"]
    elif market.startswith("rush"):
        keys=["carry_share","carries","snap_share","goal_line_carries"]
    else:
        keys=["snap_share"]
    available=[k for k in keys if k in u]
    base=35+min(50,len(available)*12)
    # Evidence quality acts as a stability/sample proxy until true weekly role CV is stored.
    q={"LOW":35,"MEDIUM":70,"HIGH":90}.get(str(p.get("evidence_quality","")).upper(),45)
    return round(_clip(.6*base+.4*q),1),available

def _signal_agreement(p,edge):
    signals=[]
    direction="OVER" if edge>=0 else "UNDER"
    # Independent signals only when the data exists.
    if abs(edge)>=.04: signals.append(("projection/market",True))
    if p.get("usage"): signals.append(("usage/opportunity",True))
    ctx=p.get("context_adjustment_pct")
    if ctx is not None and abs(float(ctx))>=.5:
        signals.append(("game script/pace",(float(ctx)>0)==(edge>0)))
    if str(p.get("evidence_quality","")).upper() in ("MEDIUM","HIGH"):
        signals.append(("recent/season sample",True))
    # Matchup and market movement are deliberately unavailable until their feeds exist.
    agree=sum(1 for _,x in signals if x)
    total=len(signals)
    score=(agree/total*100) if total else 35
    return round(score,1),agree,total,direction,[name for name,x in signals if x],[name for name,x in signals if not x]

def _risk_flags(p):
    flags=[]
    unavailable=[]
    if str(p.get("evidence_quality","")).upper()=="LOW": flags.append("small/unstable recent sample")
    if not p.get("usage"): flags.append("limited role/usage fields")
    if not p.get("book"): flags.append("live sportsbook pair unavailable")
    # Do not invent these.
    unavailable += ["automated injury/depth-chart status","prop opening-line movement","bet%/money%"]
    return flags,unavailable

def _tier(score,flags):
    # Tier A requires both a high score and no major evidence-quality flags.
    major=any(x in flags for x in ["small/unstable recent sample","limited role/usage fields","live sportsbook pair unavailable"])
    if score>=80 and not major:return "TIER A"
    if score>=65:return "TIER B"
    return "TIER C"

def _prop_strength(p, edge):
    edge_component=_clip(abs(edge)/.15*100)
    role,role_fields=_role_certainty(p)
    signal_score,agree,total,direction,for_signals,against_signals=_signal_agreement(p,edge)
    variance_score,variance_label=_variance_profile(p)
    ctx_score=70 if p.get("context_adjustment_pct") is not None else 35
    market_quality=85 if p.get("book") and p.get("line") is not None and p.get("no_vig_market_over") is not None else 25
    flags,unavailable=_risk_flags(p)

    # Six requested dimensions: role, line value, stacked signals, market, variance, context/risk.
    # Market confirmation is conservative until historical/opening line movement exists.
    market_confirmation=50 if market_quality>=80 else 25
    risk_score=max(20,85-15*len(flags))
    score=(.25*edge_component + .20*role + .20*signal_score +
           .10*market_confirmation + .15*variance_score + .10*((ctx_score+risk_score)/2))
    score-=min(18,6*len(flags))
    score=_clip(score)
    tier=_tier(score,flags)
    components={
        "projection_edge":round(edge_component,1),
        "role_certainty":round(role,1),
        "signal_agreement":round(signal_score,1),
        "market_confirmation":round(market_confirmation,1),
        "variance_predictability":round(variance_score,1),
        "context_risk":round((ctx_score+risk_score)/2,1)
    }
    detail={
        "signals_agree":agree,"signals_available":total,"direction":direction,
        "supporting_signals":for_signals,"conflicting_signals":against_signals,
        "role_fields_available":role_fields,"variance":variance_label,
        "data_unavailable":unavailable
    }
    return round(score,1),tier,components,flags,detail

def _game_strength(edge_points,g,kind):
    # Current public feature set supports model/market gap + feature completeness + availability.
    edge_component=_clip(edge_points/5*100)
    fa=float(g.get("features_available") or 0); ft=float(g.get("features_total") or 0)
    data_component=_clip((fa/ft*100) if ft else 45)
    availability=85 if g.get("availability_status") not in ("UNCERTAIN","MISSING") else 45
    context=70 if g.get("projected_total") is not None and g.get("projected_home") is not None else 40
    market_quality=85
    # Avoid pretending we have SOS/weather/injury certainty if not yet connected.
    score=.45*edge_component+.25*data_component+.10*availability+.10*context+.10*market_quality
    if kind=="TOTAL" and g.get("projected_total") is None: score-=15
    score=_clip(score)
    return round(score,1),("TIER A" if score>=80 else "TIER B" if score>=65 else "TIER C"),{
        "edge":round(edge_component,1),"football_data":round(data_component,1),
        "availability_certainty":round(availability,1),"game_environment":round(context,1),
        "market_quality":round(market_quality,1)
    }
def game_bets(predictions, odds_payload):
    if not odds_payload or not odds_payload.get("ok"): return []
    events=odds_payload.get("data") or []; bets=[]
    for g in predictions:
        e=_closest_event(g,events)
        if not e: continue
        ms=_markets(e); home=_norm(g.get("home")); away=_norm(g.get("away"))
        sp=_best_pair(ms,"spreads",[home,away])
        if sp:
            book,os=sp; d={o["name"]:o for o in os}; mh=d[home].get("point")
            fair=g.get("adjusted_fair_home_spread",g.get("fair_home_spread"))
            if mh is not None and fair is not None:
                edge=float(mh)-float(fair); side=home if edge>0 else away
                strength,label,components=_game_strength(abs(edge),g,"SPREAD")
                bets.append({"type":"SPREAD","game":f"{away} @ {home}","selection":side,
                    "line":d[side].get("point"),"price":d[side].get("price"),"book":book,
                    "edge_points":round(abs(edge),1),"model":f"fair {home} {float(fair):+.1f}",
                    "strength_score":strength,"strength_label":label,"strength_components":components,
                    "reason":"model fair spread vs current sportsbook spread"})
        tot=_best_pair(ms,"totals",["Over","Under"])
        if tot:
            book,os=tot; d={o["name"]:o for o in os}; line=d["Over"].get("point"); proj=g.get("projected_total")
            if line is not None and proj is not None:
                diff=float(proj)-float(line); side="Over" if diff>0 else "Under"
                strength,label,components=_game_strength(abs(diff),g,"TOTAL")
                bets.append({"type":"TOTAL","game":f"{away} @ {home}","selection":side,
                    "line":line,"price":d[side].get("price"),"book":book,"edge_points":round(abs(diff),1),
                    "model":f"projected total {float(proj):.1f}","strength_score":strength,
                    "strength_label":label,"strength_components":components,
                    "reason":"model projected total vs current sportsbook total"})
    return bets
def prop_bets(props):
    out=[]
    for p in props:
        edge=p.get("edge")
        if edge is None: continue
        side="Over" if edge>=0 else "Under"
        prob=p.get("over_probability") if side=="Over" else p.get("under_probability")
        market=p.get("no_vig_market_over")
        if side=="Under" and market is not None: market=1-market
        strength,label,components,penalties,detail=_prop_strength(p,float(edge))
        out.append({"type":"PROP","game":p.get("team",""),
            "selection":f'{p.get("player")} {side} {p.get("line")} {p.get("market","").replace("_"," ")}',
            "line":p.get("line"),"price":p.get("over_odds") if side=="Over" else p.get("under_odds"),
            "book":p.get("book"),"probability":prob,"market_probability":market,
            "probability_edge":round(abs(float(edge)),4),"model":f'projection {p.get("projection")}',
            "strength_score":strength,"strength_label":label,"strength_components":components,
            "penalties":penalties,"strength_detail":detail,"reason":"model probability vs no-vig sportsbook probability"})
    return out
def rank(game_rows, prop_rows, min_spread_edge=1.5, min_prop_edge=.04):
    qualified=[x for x in game_rows if x.get("edge_points",0)>=min_spread_edge]
    qualified += [x for x in prop_rows if x.get("probability_edge",0)>=min_prop_edge]
    qualified.sort(key=lambda x:(x.get("strength_score",0),
                                 x.get("probability_edge",0) or x.get("edge_points",0)),reverse=True)
    return qualified[:20]
