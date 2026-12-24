"""Opportunity-first, prior-shrunk NFL player prop projections.

Uses only columns actually present in nflreadpy weekly stats. Missing advanced
route/pressure/coverage inputs are explicitly flagged, never fabricated.
"""
import math

COUNT_MARKETS = {'passing_attempts','passing_completions','passing_tds','passing_interceptions','rushing_attempts','receptions','receiving_tds','rushing_tds','targets'}
TD_MARKETS = {'passing_tds','receiving_tds','rushing_tds'}


def avg(values):
    return sum(values)/len(values) if values else None


def shrink(recent, prior, league_default, strength=6):
    """Empirical Bayes-style shrinkage, not a fitted posterior."""
    recent = [float(x) for x in recent if x is not None]
    anchor = prior if prior is not None else league_default
    if anchor is None: return avg(recent)
    if not recent: return anchor
    return (sum(recent)+strength*anchor)/(len(recent)+strength)


def _safe_ratio(a,b):
    return a/b if a is not None and b is not None and b>0 else None


def _column_values(hist, names, season=None, n=None):
    import polars as pl
    col = next((c for c in names if c in hist.columns), None)
    if col is None: return []
    h = hist.filter(pl.col('season')==season) if season is not None and 'season' in hist.columns else hist
    values = h.select(pl.col(col).cast(pl.Float64, strict=False)).to_series().to_list()
    values = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    return values[-n:] if n else values


def estimate(hist, market, season, baseline):
    """Return projection and metadata; fall back to baseline if volume is unavailable."""
    prev = season-1
    # Direct observed opportunities; don't infer missing routes/snaps.
    volume_map = {
        'passing_yards':(['attempts','passing_attempts'],['passing_yards'],['attempts','passing_attempts']),
        'passing_completions':(['attempts','passing_attempts'],['completions','passing_completions'],['attempts','passing_attempts']),
        'passing_tds':(['attempts','passing_attempts'],['passing_tds'],['attempts','passing_attempts']),
        'passing_interceptions':(['attempts','passing_attempts'],['interceptions','passing_interceptions'],['attempts','passing_attempts']),
        'rushing_yards':(['carries','rushing_attempts'],['rushing_yards'],['carries','rushing_attempts']),
        'receiving_yards':(['targets'],['receiving_yards'],['targets']),
        'receptions':(['targets'],['receptions'],['targets']),
        'receiving_tds':(['targets'],['receiving_tds'],['targets']),
        'rushing_tds':(['carries','rushing_attempts'],['rushing_tds'],['carries','rushing_attempts']),
    }
    if market not in volume_map:
        return baseline, {'quality_tier':'UNVERIFIED','quality_score':None,'projection_method':'shrunk historical baseline','reasons':['No supported opportunity-to-efficiency decomposition for this market']}
    opportunity_cols, result_cols, denominator_cols = volume_map[market]
    current_opp=_column_values(hist,opportunity_cols,season)
    prior_opp=_column_values(hist,opportunity_cols,prev)
    current_result=_column_values(hist,result_cols,season)
    prior_result=_column_values(hist,result_cols,prev)
    if not current_opp or not current_result:
        return baseline, {'quality_tier':'UNVERIFIED','quality_score':None,'projection_method':'shrunk historical baseline','reasons':['Missing current-season opportunity or result data']}
    # A longer current-season role baseline plus modest recent role sensitivity.
    prior_role=avg(prior_opp)
    season_role=avg(current_opp)
    recent_role=avg(current_opp[-3:])
    role_anchor=prior_role if prior_role is not None else season_role
    projected_opp=max(0, 0.55*shrink(current_opp,role_anchor,season_role,4)+0.45*shrink(current_opp[-3:],season_role,season_role,5))
    # Efficiency calculated as totals / opportunities, not an average of unstable game ratios.
    prior_rate=_safe_ratio(sum(prior_result),sum(prior_opp)) if prior_opp and prior_result and len(prior_opp)==len(prior_result) else None
    current_rate=_safe_ratio(sum(current_result),sum(current_opp)) if len(current_opp)==len(current_result) else None
    if current_rate is None:
        return baseline, {'quality_tier':'UNVERIFIED','quality_score':None,'projection_method':'shrunk historical baseline','reasons':['Efficiency denominator unavailable']}
    anchor=prior_rate if prior_rate is not None else current_rate
    # Touchdowns are noisy: strongly shrink; otherwise stabilize with prior season.
    effective_opp=sum(current_opp)
    pseudo_opp=(90 if market in TD_MARKETS else 35)
    efficiency=(current_rate*effective_opp + anchor*pseudo_opp)/(effective_opp+pseudo_opp) if effective_opp+pseudo_opp else anchor
    projection=max(0,projected_opp*efficiency)
    games=len(current_opp)
    role_consistency=1/(1+((math.sqrt(sum((v-season_role)**2 for v in current_opp)/games)/max(season_role,1)) if games else 1))
    # Reliability reflects sample and role consistency; not a ranking of intrinsic talent.
    reliability=round(100*(0.65*min(1,games/10)+0.35*role_consistency),1)
    tier='HIGH' if reliability>=75 and games>=6 else ('MEDIUM' if reliability>=50 and games>=3 else 'LOW')
    return projection, {'quality_tier':tier,'quality_score':reliability,'projection_method':'opportunity x prior-shrunk efficiency',
        'projected_opportunities':round(projected_opp,2),'efficiency_per_opportunity':round(efficiency,4),
        'prior_season_efficiency':round(prior_rate,4) if prior_rate is not None else None,
        'current_season_efficiency':round(current_rate,4),'recent_opportunities':round(recent_role,2),
        'season_opportunities':round(season_role,2),'games_sampled':games,
        'reasons':['Recent production does not independently increase efficiency', 'Prior-season efficiency anchors noisy current-season results' if prior_rate is not None else 'No prior-season efficiency; current-season rate used as anchor']}


def probability_over(market, line, mean, sd):
    """Discrete Poisson tail for rare TDs; continuity-corrected normal otherwise."""
    if market in TD_MARKETS:
        # P(X>line) for integer-valued touchdowns
        k=math.floor(line)
        if k<0:return 1.0
        term=math.exp(-mean)
        cdf=term
        for i in range(1,k+1):
            term*=mean/i
            cdf+=term
        return max(0,min(1,1-cdf))
    if market in COUNT_MARKETS:
        line=math.floor(line)+0.5
    return max(0,min(1,1-0.5*(1+math.erf((line-mean)/max(sd,1e-6)/math.sqrt(2)))))
