"""V5.2 1st-quarter betting board. Reads cached odds only; never spends Odds API credits.

Markets (fetched with update_first_quarter.py): 1Q moneyline, spread, total, team totals and
QB 1Q passing yards. Same market-first approach as the Betting Board: every book is devigged,
sharp books and exchanges set the fair price, and a 1Q model is blended in as one input.

1Q model: each team's expected 1Q points = its market team total (sharp spread + total) x how
much of its scoring comes in the 1st quarter, averaged with how much the opponent gives up in
the 1st quarter (both shrunk to the league share). Points come as touchdowns (7) and field
goals (3), so the model knows how often a 1Q ends 0-0, tied, or lands on 3 and 7.
"""
import glob
import json
import math
import time
from pathlib import Path
from statistics import NormalDist

import market_engine as me
import law_of_touchdowns as law
from best_bets import TEAM

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / 'data' / 'odds_cache'
MARKETS = ['h2h_q1', 'spreads_q1', 'totals_q1', 'team_totals_q1', 'player_pass_yds_q1']
LEAGUE_Q1_SHARE = 0.20       # share of a team's points scored in the 1st quarter
LEAGUE_TEAM_POINTS = 22.5
TD_SHARE = 0.68              # share of 1Q points that come from touchdowns
SHRINK_GAMES = 4
QB_Q1_YDS = 50.0             # league-average starting QB 1Q passing yards
QB_Q1_SD = 28.0
_cache = {}

ABBR = {}
for k, v in TEAM.items():
    if k not in ('LAR', 'WSH'):
        ABBR[v] = k


def _poisson(lam, k):
    return math.exp(-lam) * lam ** k / math.factorial(k)


def team_pmf(exp_pts):
    """P(team scores n points in the 1Q) from Poisson touchdowns (7) and field goals (3)."""
    lam_td = max(exp_pts, 0.01) * TD_SHARE / 7
    lam_fg = max(exp_pts, 0.01) * (1 - TD_SHARE) / 3
    pmf = {}
    for a in range(5):
        for b in range(5):
            p = _poisson(lam_td, a) * _poisson(lam_fg, b)
            pmf[7 * a + 3 * b] = pmf.get(7 * a + 3 * b, 0) + p
    tot = sum(pmf.values())
    return {k: v / tot for k, v in pmf.items()}


def _game_pmfs(home_pts, away_pts):
    h, a = team_pmf(home_pts), team_pmf(away_pts)
    margin, total = {}, {}
    for x, px in h.items():
        for y, py in a.items():
            margin[x - y] = margin.get(x - y, 0) + px * py
            total[x + y] = total.get(x + y, 0) + px * py
    return h, a, margin, total


def _over(pmf, line):
    """(P over, P under, P push) for a points line."""
    o = sum(p for k, p in pmf.items() if k > line)
    u = sum(p for k, p in pmf.items() if k < line)
    return o, u, max(0.0, 1 - o - u)


# ---------------------------------------------------------------- 1Q team profiles from play-by-play
def _profiles():
    if 'prof' in _cache and time.time() - _cache['prof'][0] < 1800:
        return _cache['prof'][1]
    out = {'teams': {}, 'qbs': {}, 'note': None}
    try:
        import nflreadpy as nfl
        import polars as pl
        from model_config import LIVE_SEASON
        df = nfl.load_pbp([LIVE_SEASON])
        df = df if isinstance(df, pl.DataFrame) else pl.from_pandas(df)
        if 'season_type' in df.columns:
            df = df.filter(pl.col('season_type') == 'REG')
        g = (df.group_by(['game_id', 'home_team', 'away_team'])
               .agg([pl.col('total_home_score').filter(pl.col('qtr') == 1).max().alias('h1'),
                     pl.col('total_away_score').filter(pl.col('qtr') == 1).max().alias('a1'),
                     pl.col('total_home_score').max().alias('hf'), pl.col('total_away_score').max().alias('af')]))
        for r in g.to_dicts():
            h1, a1 = r['h1'] or 0, r['a1'] or 0
            for team, f1, a1_, ff, af in ((r['home_team'], h1, a1, r['hf'] or 0, r['af'] or 0),
                                          (r['away_team'], a1, h1, r['af'] or 0, r['hf'] or 0)):
                t = out['teams'].setdefault(team, {'g': 0, 'for1': 0, 'against1': 0, 'for': 0, 'against': 0})
                t['g'] += 1; t['for1'] += f1; t['against1'] += a1_; t['for'] += ff; t['against'] += af
        q = (df.filter((pl.col('qtr') == 1) & pl.col('passer_player_id').is_not_null())
               .group_by(['passer_player_id', 'game_id', 'posteam', 'week'])
               .agg([pl.col('passing_yards').fill_null(0).sum().alias('yds'), pl.len().alias('plays')]))
        _, names = law._positions([LIVE_SEASON])
        for r in q.to_dicts():
            if r['plays'] < 4:
                continue  # backup / garbage-time cameo
            x = out['qbs'].setdefault(r['passer_player_id'], {'games': [], 'team': r['posteam'], 'week': -1,
                                                                'name': names.get(r['passer_player_id'], r['passer_player_id'])})
            x['games'].append(float(r['yds']))
            if r['week'] >= x['week']:
                x['week'], x['team'] = r['week'], r['posteam']
    except Exception as e:
        out['note'] = f'1Q play-by-play unavailable ({str(e)[:100]}); using league averages.'
    _cache['prof'] = (time.time(), out)
    return out


def _share(num, den, n):
    raw = num / den if den else LEAGUE_Q1_SHARE
    w = n / (n + SHRINK_GAMES)
    return LEAGUE_Q1_SHARE + w * (raw - LEAGUE_Q1_SHARE)


def expected_q1(team, opp, team_points, prof):
    t = prof['teams'].get(team, {}); o = prof['teams'].get(opp, {})
    off = _share(t.get('for1', 0), t.get('for', 0), t.get('g', 0))
    dfn = _share(o.get('against1', 0), o.get('against', 0), o.get('g', 0))
    return team_points * (off + dfn) / 2, off, dfn


def _qb_projection(name, team, opp, prof):
    import game_script
    key = law._norm(name)
    qb = next((v for v in prof['qbs'].values() if law._norm(v['name']) == key), None)
    if not qb:
        return None
    n = len(qb['games'])
    base = (sum(qb['games']) + SHRINK_GAMES * QB_Q1_YDS) / (n + SHRINK_GAMES)
    why = [f'{n} games averaging {sum(qb["games"]) / n:.0f} 1Q pass yds (shrunk to {base:.0f})']
    m = 1.0
    try:
        gs = game_script.script_for(team)
        if gs:
            m *= gs['pass_mult']
            why.append(f'game script: {gs["label"]} (pass x{gs["pass_mult"]:.2f})')
    except Exception:
        pass
    try:
        dm, note, _ = law.defense_matchup(opp, 'passing_yards', 'QB')
        m *= dm
        if note:
            why.append(note)
    except Exception:
        pass
    return {'projection': base * m, 'sd': QB_Q1_SD, 'why': why}


# ---------------------------------------------------------------- odds
def _cached_events():
    out = []
    for path in glob.glob(str(CACHE / 'q1_*.json')):
        try:
            obj = json.loads(Path(path).read_text())
        except Exception:
            continue
        if obj.get('ok') and isinstance(obj.get('data'), dict):
            out.append((obj['data'], obj.get('fetched_at')))
    return out


def _offers(event):
    """{(market, key, line): [offer]} where key is the side-A name (home team / Over-team / player)."""
    home, away = event.get('home_team'), event.get('away_team')
    groups = {}
    for b in event.get('bookmakers', []):
        for m in b.get('markets', []):
            mk, outs = m.get('key'), m.get('outcomes', [])
            pairs = {}
            if mk == 'h2h_q1':
                d = {o.get('name'): o.get('price') for o in outs}
                if home in d and away in d and 'Draw' not in d:
                    pairs[('h2h_q1', home, None)] = (d[home], d[away], ('home', 'away'))
            elif mk == 'spreads_q1':
                d = {o.get('name'): o for o in outs}
                if home in d and away in d and d[home].get('point') is not None:
                    pairs[('spreads_q1', home, float(d[home]['point']))] = (d[home]['price'], d[away]['price'], (home, away))
            elif mk in ('totals_q1', 'team_totals_q1', 'player_pass_yds_q1'):
                tmp = {}
                for o in outs:
                    side = str(o.get('name') or '').lower()
                    if side not in ('over', 'under') or o.get('point') is None:
                        continue
                    who = o.get('description') if mk != 'totals_q1' else 'game'
                    tmp.setdefault((who, float(o['point'])), {})[side] = o.get('price')
                for (who, pt), pr in tmp.items():
                    if 'over' in pr and 'under' in pr:
                        pairs[(mk, who, pt)] = (pr['over'], pr['under'], ('Over', 'Under'))
            for key, (pa, pb, sides) in pairs.items():
                try:
                    pa, pb = float(pa), float(pb)
                except (TypeError, ValueError):
                    continue
                fa, fb = me.devig_power(me.implied(pa), me.implied(pb))
                groups.setdefault(key, []).append({
                    'book': b.get('key'), 'title': b.get('title') or b.get('key'), 'prices': (pa, pb), 'fair': (fa, fb),
                    'hold': me.implied(pa) + me.implied(pb) - 1, 'weight': me._weight(b.get('key')),
                    'exchange': b.get('key') in me.EXCHANGES, 'sides': sides, 'line': key[2],
                    'last_update': m.get('last_update') or b.get('last_update')})
    return groups


def _label(mk, who, line, side, home, away):
    if mk == 'h2h_q1':
        return f'{home if side == 0 else away} 1Q ML'
    if mk == 'spreads_q1':
        return f'{home} 1Q {line:+g}' if side == 0 else f'{away} 1Q {-line:+g}'
    if mk == 'totals_q1':
        return f'1Q {"Over" if side == 0 else "Under"} {line:g}'
    if mk == 'team_totals_q1':
        return f'{who} 1Q {"Over" if side == 0 else "Under"} {line:g} pts'
    return f'{who} 1Q {"Over" if side == 0 else "Under"} {line:g} pass yds'


def _model_sides(mk, who, line, game, qb):
    """(P side A wins, P side B wins, P push) from the 1Q model, or None."""
    if mk == 'h2h_q1':
        m = game['margin']
        return sum(p for k, p in m.items() if k > 0), sum(p for k, p in m.items() if k < 0), m.get(0, 0)
    if mk == 'spreads_q1':
        m = game['margin']  # home covers when margin + line > 0
        a = sum(p for k, p in m.items() if k + line > 0)
        b = sum(p for k, p in m.items() if k + line < 0)
        return a, b, max(0.0, 1 - a - b)
    if mk == 'totals_q1':
        return _over(game['total'], line)
    if mk == 'team_totals_q1':
        pmf = game['home_pmf'] if who == game['home_full'] else game['away_pmf'] if who == game['away_full'] else None
        return _over(pmf, line) if pmf else None
    if mk == 'player_pass_yds_q1' and qb:
        o = 1 - NormalDist(qb['projection'], qb['sd']).cdf(line)
        return o, 1 - o, 0.0
    return None


def board(bankroll=1000, kelly_fraction=.25, model_weight=.30, min_ev=.02, max_bet_pct=.02, my_books=None, all_weeks=False):
    prof = _profiles()
    lines = me.implied_lines()
    my_books = set(my_books or me.DEFAULT_MY_BOOKS)
    games, bets = [], []
    now = time.time()
    fetched = []
    for ev, fetched_at in _cached_events():
        try:
            from datetime import datetime
            if datetime.fromisoformat(ev['commence_time'].replace('Z', '+00:00')).timestamp() <= now:
                continue
        except (KeyError, ValueError):
            continue
        if not all_weeks and not me.in_current_week(ev):
            continue  # current NFL week only
        fetched.append(fetched_at)
        home, away = ev.get('home_team'), ev.get('away_team')
        h, a = ABBR.get(home, home), ABBR.get(away, away)
        L = lines.get((away, home))
        hp = L['home_points'] if L else LEAGUE_TEAM_POINTS
        ap = L['away_points'] if L else LEAGUE_TEAM_POINTS
        eh, sh_off, sh_def = expected_q1(h, a, hp, prof)
        ea, sa_off, sa_def = expected_q1(a, h, ap, prof)
        hpmf, apmf, margin, total = _game_pmfs(eh, ea)
        game = {'margin': margin, 'total': total, 'home_pmf': hpmf, 'away_pmf': apmf, 'home_full': home, 'away_full': away}
        games.append({'game': f'{away} @ {home}', 'commence_time': ev.get('commence_time'),
                      'home': h, 'away': a, 'home_q1_pts': round(eh, 2), 'away_q1_pts': round(ea, 2),
                      'home_fast_start': round(sh_off / LEAGUE_Q1_SHARE, 2), 'away_fast_start': round(sa_off / LEAGUE_Q1_SHARE, 2),
                      'home_def_q1': round(sh_def / LEAGUE_Q1_SHARE, 2), 'away_def_q1': round(sa_def / LEAGUE_Q1_SHARE, 2),
                      'p_tie': round(margin.get(0, 0), 3), 'p_scoreless': round(total.get(0, 0), 3),
                      'p_home_lead': round(sum(p for k, p in margin.items() if k > 0), 3),
                      'team_points_source': L['source'] if L else 'league average (no game lines cached)'})
        groups = _offers(ev)
        for (mk, who, line), offers in groups.items():
            qb = None
            if mk == 'player_pass_yds_q1':
                rec = next((v for v in prof['qbs'].values() if law._norm(v['name']) == law._norm(who)), None)
                if rec:
                    team = rec['team'] if rec['team'] in (h, a) else h
                    qb = _qb_projection(who, team, a if team == h else h, prof)
            model = _model_sides(mk, who, line, game, qb)
            sharp = [o for o in offers if o['weight'] >= me.SHARP_MIN_WEIGHT]
            pool = sharp or offers
            wsum = sum(o['weight'] * me._liquidity_weight(o) for o in pool)
            dec_a = sum(o['weight'] * me._liquidity_weight(o) * o['fair'][0] for o in pool) / wsum
            push = model[2] if model else 0.0
            ref = max(pool, key=lambda o: (o['weight'] * me._liquidity_weight(o), -o['hold']))
            for side in (0, 1):
                p_mkt = (dec_a if side == 0 else 1 - dec_a) * (1 - push)
                p_mod = None if not model else model[side]
                w = model_weight if p_mod is not None else 0.0
                p_win = (1 - w) * p_mkt + w * p_mod if p_mod is not None else p_mkt
                for o in offers:
                    if o['book'] not in my_books:
                        continue
                    price = o['prices'][side]; dec = me.american_to_decimal(price)
                    ev_ = p_win * (dec - 1) - (1 - p_win - push)
                    if ev_ < .005:
                        continue
                    mult, why = 1.0, []
                    width = 1.0 if ref['hold'] <= .045 else .85 if ref['hold'] <= .06 else .7 if ref['hold'] <= .08 else .5
                    mult *= width; why.append(f'Market width ×{width:.2f} (hold {ref["hold"]:.1%} at {ref["title"]})')
                    best_a = max(offers, key=lambda x: me.american_to_decimal(x['prices'][0]))
                    best_b = max(offers, key=lambda x: me.american_to_decimal(x['prices'][1]))
                    crossed = me.implied(best_a['prices'][0]) + me.implied(best_b['prices'][1]) < 1 and best_a['book'] != best_b['book']
                    if crossed:
                        mult *= 1.25; why.append('Crossed market ×1.25')
                    act = .5 if mk == 'player_pass_yds_q1' else .6
                    mult *= act; why.append(f'Market activity ×{act:.2f} (1st-quarter markets are thinner)')
                    others = [x for x in sharp if x['book'] != o['book']]
                    beats = sum(1 for x in others if x['fair'][side] * (1 - push) * (dec - 1) - (1 - x['fair'][side] * (1 - push) - push) > 0)
                    all_sharp = len(others) >= 2 and beats == len(others)
                    if all_sharp:
                        mult *= 2.0; why.append(f'+EV against all {len(others)} sharp books ×2')
                    if not sharp:
                        mult *= .5; why.append('No sharp book or exchange priced this ×0.50')
                    if p_mod is not None:
                        if p_mod >= p_mkt:
                            why.append(f'1Q model agrees ({p_mod:.0%} vs market {p_mkt:.0%})')
                        else:
                            mult *= .75; why.append(f'1Q model disagrees ×0.75 ({p_mod:.0%} vs market {p_mkt:.0%})')
                    if qb:
                        why += qb['why']
                    if push >= .02:
                        why.append(f'Push chance {push:.0%} (refunded)')
                    mult = min(mult, 2.5)
                    k = me.kelly_full(p_win, push, dec)
                    stake_pct = min(max_bet_pct, k * kelly_fraction * mult)
                    verdict = 'BET' if ev_ >= min_ev and stake_pct > 0 and (sharp or p_mod is not None) else 'LEAN'
                    b = {'game': f'{away} @ {home}', 'commence_time': ev.get('commence_time'), 'market': mk,
                         'bet': _label(mk, who, line, side, home, away), 'book': o['title'], 'book_key': o['book'],
                         'price': price, 'market_fair_prob': round(p_mkt, 4), 'market_fair_odds': me.fair_american(p_mkt / (1 - push) if push < 1 else None),
                         'model_prob': None if p_mod is None else round(p_mod, 4),
                         'projection': round(qb['projection'], 1) if qb else None, 'push_prob': round(push, 4),
                         'ev': round(ev_, 4), 'multiplier': round(mult, 2), 'stake_pct': round(stake_pct, 4),
                         'stake': round(stake_pct * bankroll, 2), 'verdict': verdict, 'crossed': crossed,
                         'all_sharp_ev': all_sharp, 'sharp_books': sorted({x['title'] for x in sharp}), 'why': why,
                         'is_prop': mk == 'player_pass_yds_q1', 'last_update': o['last_update'],
                         'key': (ev.get('id'), mk, who, side)}
                    b['grade'], b['grade_score'] = me.grade(b)
                    bets.append(b)
    best = {}
    for b in bets:
        if b['key'] not in best or b['ev'] > best[b['key']]['ev']:
            best[b['key']] = b
    out = sorted(best.values(), key=lambda b: (b['verdict'] != 'BET', -b['grade'], -b['stake'], -b['ev']))
    for b in out:
        b.pop('key', None)
    return {'status': 'CACHED' if games else 'NOT_FETCHED', 'games': games, 'bets': out,
            'total_stake': round(sum(b['stake'] for b in out if b['verdict'] == 'BET'), 2),
            'odds_fetched_at': max(fetched) if fetched else None, 'note': prof.get('note'),
            'settings': {'bankroll': bankroll, 'kelly_fraction': kelly_fraction, 'model_weight': model_weight,
                         'min_ev': min_ev, 'max_bet_pct': max_bet_pct}}
