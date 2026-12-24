"""V5.1 game script: who is expected to lead, and what that does to pass/run volume.

The market's spread and total (sharp books first, football model as fallback) give each team's
expected margin and points. A team expected to trail throws more and runs less; a team expected
to lead runs more and throws less; a higher total means more plays for both sides.

Player baselines already contain the scripts a team usually plays in (a good team's RB already
has a lot of "leading" carries), so only the DIFFERENCE from the team's season-average margin
and game total is applied. That stops double counting.
"""
import time
from best_bets import TEAM
import market_engine

LEAGUE_PASS_RATE = 0.58      # share of offensive plays that are passes, neutral script
PASS_RATE_PER_POINT = 0.007  # each point of expected deficit adds ~0.7 pts of pass rate
PLAYS_PER_TOTAL_POINT = 0.004
PASS_RATE_CAP = 0.08
PLAYS_CAP = 0.04
SHRINK_GAMES = 3             # season averages are shrunk toward 0 / league total with few games
LEAGUE_TOTAL = 44.0

_CACHE = {'at': 0, 'hist': None}
_LINES = {'at': 0, 'val': None}


def _lines():
    if _LINES['val'] is None or time.time() - _LINES['at'] > 30:
        try:
            _LINES.update(at=time.time(), val=market_engine.implied_lines())
        except Exception:
            _LINES.update(at=time.time(), val={})
    return _LINES['val']


def _clip(x, lo, hi):
    return max(lo, min(hi, x))


def _team_history():
    """Season-to-date average margin and game total per team (nflverse codes). Cached 15 minutes."""
    if _CACHE['hist'] is not None and time.time() - _CACHE['at'] < 900:
        return _CACHE['hist']
    hist = {}
    try:
        import nflreadpy as nfl
        import polars as pl
        from model_config import LIVE_SEASON
        sch = nfl.load_schedules([LIVE_SEASON])
        sch = sch if isinstance(sch, pl.DataFrame) else pl.from_pandas(sch)
        sch = sch.filter(pl.col('home_score').is_not_null())
        for r in sch.to_dicts():
            h, a = r['home_team'], r['away_team']
            hs, as_ = float(r['home_score']), float(r['away_score'])
            for team, m in ((h, hs - as_), (a, as_ - hs)):
                x = hist.setdefault(team, {'margins': [], 'totals': []})
                x['margins'].append(m)
                x['totals'].append(hs + as_)
    except Exception:
        hist = {}
    _CACHE.update(at=time.time(), hist=hist)
    return hist


def _baseline(team):
    """Shrunk season-average margin and total, i.e. the script already inside the player's baseline."""
    x = _team_history().get(team)
    if not x or not x['margins']:
        return 0.0, LEAGUE_TOTAL, 0
    n = len(x['margins'])
    k = n / (n + SHRINK_GAMES)
    m = sum(x['margins']) / n * k
    t = LEAGUE_TOTAL + (sum(x['totals']) / n - LEAGUE_TOTAL) * k
    return m, t, n


def _full(abbr):
    return TEAM.get(str(abbr or '').upper(), abbr)


def _expected(team, game_context=None, lines=None):
    """(opponent, expected margin, expected total, team points, source) for team's next game."""
    lines = lines if lines is not None else _lines()
    full = _full(team)
    for (away, home), L in lines.items():
        if full in (away, home):
            is_home = full == home
            margin = -L['home_spread'] if is_home else L['home_spread']
            opp = away if is_home else home
            pts = L['home_points'] if is_home else L['away_points']
            return opp, margin, L['total'], pts, L['source']
    for g in game_context or []:
        if team in (g.get('home'), g.get('away')) and g.get('projected_home') is not None:
            is_home = g.get('home') == team
            m = float(g['projected_home']) - float(g['projected_away'])
            pts = g['projected_home'] if is_home else g['projected_away']
            return (g.get('away') if is_home else g.get('home')), (m if is_home else -m), float(g.get('projected_total') or LEAGUE_TOTAL), pts, 'football model'
    return None


def script_for(team, game_context=None, lines=None):
    """Game-script multipliers for one team (nflverse code, e.g. 'BUF')."""
    exp = _expected(team, game_context, lines)
    if not exp:
        return None
    opp, margin, total, pts, source = exp
    base_m, base_t, n = _baseline(team)
    d_margin = margin - base_m
    shift = _clip(-PASS_RATE_PER_POINT * d_margin, -PASS_RATE_CAP, PASS_RATE_CAP)
    pass_rate = LEAGUE_PASS_RATE + shift
    plays = 1 + _clip(PLAYS_PER_TOTAL_POINT * (total - base_t), -PLAYS_CAP, PLAYS_CAP)
    pass_mult = pass_rate / LEAGUE_PASS_RATE * plays
    rush_mult = (1 - pass_rate) / (1 - LEAGUE_PASS_RATE) * plays
    role = f"{'Favored' if margin > 0 else 'Underdog'} by {abs(margin):.1f}" if abs(margin) >= .5 else 'Pick em'
    if pass_mult / plays >= 1.02:
        label = f'{role}: throws more than usual'
    elif rush_mult / plays >= 1.02:
        label = f'{role}: runs more than usual'
    else:
        label = f'{role}: usual pass/run mix'
    return {
        'team': team, 'opponent': opp, 'expected_margin': round(margin, 1), 'expected_total': round(total, 1),
        'team_points': pts, 'source': source, 'season_avg_margin': round(base_m, 1), 'games_in_baseline': n,
        'pass_rate': round(pass_rate, 3), 'pass_mult': round(pass_mult, 3), 'rush_mult': round(rush_mult, 3),
        'plays_mult': round(plays, 3), 'label': label,
        'note': (f"{team} expected {'to win' if margin > 0 else 'to lose'} by {abs(margin):.1f} ({source}), "
                 f"season avg {base_m:+.1f}: pass rate {pass_rate:.0%}, pass volume x{pass_mult:.2f}, run volume x{rush_mult:.2f}"),
    }


def factor(team, market, position=None, game_context=None, lines=None):
    """(multiplier, pct change, reasons) for a player prop market. TD props are left to Law of TDs."""
    s = script_for(team, game_context, lines)
    if not s:
        return 1.0, 0.0, []
    pos = str(position or '').upper()
    if market in ('receiving_tds', 'rushing_tds', 'passing_longest_completion'):
        return 1.0, 0.0, [s['note']]
    if market.startswith('passing') or market in ('receiving_yards', 'receptions', 'targets'):
        m = s['pass_mult']
    elif market.startswith('rushing'):
        # QB runs are mostly scrambles and designed runs that don't fade when trailing.
        m = s['plays_mult'] if pos == 'QB' else s['rush_mult']
    else:
        m = 1.0
    if market == 'passing_tds':
        m = 1 + (m - 1) * 0.5  # more throws, but trailing teams also score less
    return m, m - 1, [s['note']]


def board(game_context=None):
    """Per-team game script for every game in the cached odds (or the model slate)."""
    lines = _lines()
    teams = []
    for (away, home) in lines:
        for full in (away, home):
            abbr = next((k for k, v in TEAM.items() if v == full and k not in ('LAR', 'WSH')), full)
            teams.append(abbr)
    if not teams:
        for g in game_context or []:
            teams += [g.get('away'), g.get('home')]
    rows = [s for s in (script_for(t, game_context, lines) for t in teams) if s]
    return rows
