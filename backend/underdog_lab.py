"""Read-only team-strength diagnostics and underdog market screening.

Uses existing nflverse game features and locally cached sportsbook odds.
No Odds API requests. Ratings are descriptive, NOT a fitted spread model.
"""
import math
import numpy as np
import polars as pl
import predictor, odds_feed

ALIASES={
'ARI':'Arizona Cardinals','ATL':'Atlanta Falcons','BAL':'Baltimore Ravens','BUF':'Buffalo Bills',
'CAR':'Carolina Panthers','CHI':'Chicago Bears','CIN':'Cincinnati Bengals','CLE':'Cleveland Browns',
'DAL':'Dallas Cowboys','DEN':'Denver Broncos','DET':'Detroit Lions','GB':'Green Bay Packers',
'HOU':'Houston Texans','IND':'Indianapolis Colts','JAX':'Jacksonville Jaguars','KC':'Kansas City Chiefs',
'LA':'Los Angeles Rams','LAC':'Los Angeles Chargers','LV':'Las Vegas Raiders','MIA':'Miami Dolphins',
'MIN':'Minnesota Vikings','NE':'New England Patriots','NO':'New Orleans Saints','NYG':'New York Giants',
'NYJ':'New York Jets','PHI':'Philadelphia Eagles','PIT':'Pittsburgh Steelers','SEA':'Seattle Seahawks',
'SF':'San Francisco 49ers','TB':'Tampa Bay Buccaneers','TEN':'Tennessee Titans','WAS':'Washington Commanders'}

def _num(v):
    try:
        f=float(v)
        return f if math.isfinite(f) else None
    except (TypeError,ValueError):return None

def _r(v,n=3):return round(v,n) if v is not None else None

def _team_match(name, code):
    a=str(name or '').lower().replace('.','').strip()
    return a in (code.lower(), ALIASES.get(code,'').lower())

def _money_ev(p,price):
    if price is None or p is None or price==0:return None
    profit=price/100 if price>0 else 100/abs(price)
    return p*profit-(1-p)

def _imp(price):
    if price is None or price==0:return None
    return 100/(100+price) if price>0 else abs(price)/(abs(price)+100)

def _team_stats():
    tg=predictor._team_games()
    if tg is None or not tg.height:return [],{}
    # Only completed team-games; do not use current/future games.
    if 'margin' in tg.columns:tg=tg.filter(pl.col('margin').is_not_null())
    if not tg.height:return [],{}
    rows=tg.to_dicts()
    stats={}
    cols=['off_epa_play','def_epa_play','off_pass_epa','def_pass_epa','off_success',
          'off_early_epa','off_explosive','def_explosive','off_pressure_allowed_proxy',
          'def_pressure_allowed_proxy','off_turnover_play_rate']
    for code in ALIASES:
        rr=sorted((x for x in rows if x.get('team')==code),key=lambda x:x.get('week') or 0)
        if not rr:continue
        def avg(c,items):
            v=[_num(x.get(c)) for x in items];v=[x for x in v if x is not None]
            return sum(v)/len(v) if v else None
        item={'team':code,'name':ALIASES[code],'games':len(rr),'wins':sum((_num(x.get('margin')) or 0)>0 for x in rr),
              'losses':sum((_num(x.get('margin')) or 0)<0 for x in rr),'ties':sum(_num(x.get('margin'))==0 for x in rr),
              'last_week':max(x.get('week') or 0 for x in rr)}
        for c in cols:
            item[c]=_r(avg(c,rr));item[c+'_l3']=_r(avg(c,rr[-3:]))
        item['actual_margin_per_game']=_r(avg('margin',rr),2)
        stats[code]=item
    # Opponent adjustment: solve y_game = team_strength - opponent_strength + noise
    # for observed EPA margin, regularized toward league mean. This is a diagnostic
    # in EPA/play units, NOT a points-based spread or a calibrated betting probability.
    games={}
    for x in rows:
        key=x.get('game_id');code=x.get('team');opp=x.get('opponent')
        if code not in stats or opp not in stats or not key:continue
        if key in games:continue
        off=_num(x.get('off_epa_play'));opp_off=_num(x.get('def_epa_play'))
        if off is None or opp_off is None:continue
        games[key]=(code,opp,off-opp_off)
    codes=sorted(stats);idx={c:i for i,c in enumerate(codes)}
    if games:
        X=np.zeros((len(games),len(codes)));y=np.zeros(len(games))
        for j,(a,b,d) in enumerate(games.values()):X[j,idx[a]]=1;X[j,idx[b]]=-1;y[j]=d
        # 4 virtual observations at zero per team: conservative early-season shrinkage.
        ridge=4.0
        strength=np.linalg.solve(X.T@X+ridge*np.eye(len(codes)),X.T@y)
        for code in codes:stats[code]['opponent_adjusted_epa_strength']=_r(float(strength[idx[code]]),4)
    else:
        for code in codes:stats[code]['opponent_adjusted_epa_strength']=None
    ranking=sorted(stats.values(),key=lambda x:x['opponent_adjusted_epa_strength'] if x['opponent_adjusted_epa_strength'] is not None else -999,reverse=True)
    for i,x in enumerate(ranking,1):x['rank']=i
    return ranking,stats

def _market(g,events):
    for e in events:
        if _team_match(e.get('home_team'),g['home']) and _team_match(e.get('away_team'),g['away']):return e
    return None

def board():
    ranking,stats=_team_stats()
    pred=predictor.current_predictions()
    cached=odds_feed.featured();events=cached.get('data',[]) if cached.get('ok') else []
    rows=[]
    for g in pred.get('games',[]):
        home,away=g.get('home'),g.get('away')
        if home not in ALIASES or away not in ALIASES:continue
        event=_market(g,events)
        hp=_num(g.get('home_win_prob'))
        if hp is None:continue
        for side,team,p in [('home',home,hp),('away',away,1-hp)]:
            other=away if side=='home' else home
            choices=[];spreads=[]
            if event:
                for book in event.get('bookmakers',[]):
                    for m in book.get('markets',[]):
                        for o in m.get('outcomes',[]):
                            if not _team_match(o.get('name'),team):continue
                            price=_num(o.get('price'));point=_num(o.get('point'))
                            if m.get('key')=='h2h' and price is not None:choices.append({'book':book.get('title') or book.get('key'),'price':price})
                            if m.get('key')=='spreads' and price is not None and point is not None:spreads.append({'book':book.get('title') or book.get('key'),'line':point,'price':price})
            # Identify market underdogs by positive ML, or positive spread when ML absent.
            best=max(choices,key=lambda x:x['price']) if choices else None
            best_spread=max(spreads,key=lambda x:x['line']) if spreads else None
            underdog=(best['price']>0) if best else (best_spread['line']>0 if best_spread else None)
            if underdog is not True:continue
            market_prob=_imp(best['price']) if best else None
            ev=_money_ev(p,best['price']) if best else None
            r=stats.get(team,{});op=stats.get(other,{})
            delta=None
            if r.get('opponent_adjusted_epa_strength') is not None and op.get('opponent_adjusted_epa_strength') is not None:
                delta=round(r['opponent_adjusted_epa_strength']-op['opponent_adjusted_epa_strength'],4)
            rows.append({'game':f'{away} @ {home}','date':g.get('date'),'team':team,'opponent':other,
                'model_win_probability':_r(p,4),'market_implied_probability':_r(market_prob,4),
                'probability_edge':_r(p-market_prob,4) if market_prob is not None else None,
                'best_moneyline':best,'best_spread':best_spread,'moneyline_expected_roi':_r(ev,4),
                'opponent_adjusted_epa_advantage':delta,'team_power_rank':r.get('rank'),
                'team_record':f"{r.get('wins',0)}-{r.get('losses',0)}",
                'model_spread':g.get('fair_home_spread') if side=='home' else -float(g.get('fair_home_spread') or 0),
                'feature_coverage':f"{g.get('features_available',0)}/{g.get('features_total',0)}",
                'status':'VALUE WATCH' if ev is not None and ev>=.05 else 'PASS / REVIEW'})
    moneylines=sorted((r for r in rows if r['moneyline_expected_roi'] is not None),key=lambda x:x['moneyline_expected_roi'],reverse=True)
    spreads=sorted((r for r in rows if r['best_spread']),key=lambda x:(x['best_spread']['line']-x['model_spread']) if x['model_spread'] is not None else -999,reverse=True)
    upsets=sorted(rows,key=lambda x:x['model_win_probability'],reverse=True)
    return {'status':'READY' if ranking else 'NO_COMPLETED_GAMES',
      'team_power_rankings':ranking,'underdog_moneylines':moneylines,'underdog_spreads':spreads,
      'upset_watch':upsets,'odds_status':cached.get('status'),'model_status':pred.get('status'),
      'odds_cached_at':cached.get('cached_at'),
      'methodology':{'power_rating':'Ridge-regularized opponent-adjusted EPA differential; diagnostic EPA/play units, not point spreads.',
        'moneyline':'Uses existing trained win model and best cached positive moneyline; EV computed at offered price.',
        'spreads':'Model spread versus best available positive spread is a point gap, NOT calibrated cover probability or spread EV.',
        'limitations':'QB availability, proprietary pass-rush win rate, reliable betting splits and market closing lines are not newly sourced. Early-season EPA ratings are shrunk. Results need walk-forward calibration.'}}
