"""V5.0 market-first betting engine. Reads cached odds only; never spends Odds API credits.

The sportsbook market is the main input. Every book's two-sided price is devigged to a
fair probability, sharp books and exchanges are weighted most, and the football model is
blended in lightly as one extra input. A bet is any price at a book you can use that beats
that fair probability. Stakes are fractional Kelly scaled by confidence multipliers:
market width, crossed markets, market activity, sharp-book agreement and model agreement.
"""
import math
from datetime import datetime, timezone
from statistics import NormalDist

import odds_feed
from config import ODDS_BOOKMAKERS
from best_bets import TEAM


# Week filter: the board shows the CURRENT NFL week only (Tuesday 5 AM ET is the boundary).
from datetime import timedelta as _td
from zoneinfo import ZoneInfo as _ZI
_ET = _ZI('America/New_York')


def current_week_window(now=None):
    """(start, end) in UTC: start of today ET -> the coming Tuesday 5:00 AM ET (on Tue/Wed, the following Tuesday)."""
    now_et = (now or datetime.now(timezone.utc)).astimezone(_ET)
    start = now_et.replace(hour=0, minute=0, second=0, microsecond=0)
    days = (1 - now_et.weekday()) % 7  # days until Tuesday
    end = (start + _td(days=days)).replace(hour=5)
    if end <= now_et:
        end += _td(days=7)
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)


def in_current_week(event, now=None):
    try:
        ko = datetime.fromisoformat(event['commence_time'].replace('Z', '+00:00'))
    except (KeyError, ValueError, AttributeError, TypeError):
        return False
    start, end = current_week_window(now)
    return start <= ko < end


def current_week_payload(payload):
    """Copy of an odds payload with only this week's events."""
    if not (payload or {}).get('ok'):
        return payload
    return {**payload, 'data': [e for e in payload.get('data') or [] if in_current_week(e)]}

# How much each book's price is trusted when building the fair line (1.0 = sharpest).
# Circa is listed for completeness; The Odds API does not carry it.
BOOK_WEIGHTS = {
    'pinnacle': 1.0, 'circasports': 1.0,
    'novig': 0.8, 'betfair_ex_eu': 0.8, 'betfair_ex_uk': 0.8,
    'prophetx': 0.75, 'betonlineag': 0.7, 'lowvig': 0.7,
    'matchbook': 0.6, 'kalshi': 0.6, 'polymarket': 0.6, 'polymarket_us': 0.6,
    'betopenly': 0.5, 'betanysports': 0.4,
    'fanduel': 0.25, 'draftkings': 0.2, 'betmgm': 0.15, 'williamhill_us': 0.15,
    'espnbet': 0.12, 'fanatics': 0.12, 'betrivers': 0.1, 'hardrockbet': 0.1,
}
SHARP_MIN_WEIGHT = 0.6
EXCHANGES = {'novig', 'prophetx', 'betfair_ex_eu', 'betfair_ex_uk', 'matchbook', 'kalshi',
             'polymarket', 'polymarket_us', 'betopenly'}
# Books a US bettor can usually place a bet at. The dashboard lets you change this list.
DEFAULT_MY_BOOKS = ['fanduel', 'draftkings', 'betmgm', 'williamhill_us', 'betrivers', 'fanatics',
                    'espnbet', 'hardrockbet', 'novig', 'prophetx', 'kalshi', 'polymarket_us']

GAME_MARKETS = ('h2h', 'spreads', 'totals')
MARGIN_SD = 13.5  # NFL final margin spread around the model's projection (points)
TOTAL_SD = 13.0

# Chance a game lands exactly on a given home margin / total. Used to compare different
# lines (e.g. +3 vs +3.5) and to price pushes. Approximate NFL frequencies.
_MARGIN_FREQ = {0: .003, 1: .025, 2: .025, 3: .09, 4: .035, 5: .022, 6: .035, 7: .06, 8: .02, 9: .015,
                10: .035, 11: .015, 12: .012, 13: .012, 14: .03, 15: .01, 16: .012, 17: .02,
                18: .01, 19: .008, 20: .01, 21: .015, 24: .012, 27: .01, 28: .01}
_TOTAL_FREQ = {37: .03, 40: .028, 41: .035, 43: .033, 44: .035, 45: .025, 47: .03, 48: .025, 51: .025, 54: .02}


def _margin_p(m):
    m = abs(int(m))
    return _MARGIN_FREQ.get(m, .008 if m <= 35 else .002)


def _total_p(t):
    return _TOTAL_FREQ.get(int(t), .022 if 30 <= t <= 60 else .01)


def _is_int(x):
    return x is not None and abs(float(x) - round(float(x))) < 1e-9


def _line_value_shift(kind, from_line, to_line):
    """Change in a side's win chance (push counted half) when its line moves from_line -> to_line.

    Spreads: line is that side's points (+3.5 better than +3). Totals: Over line (lower is better
    for the Over); pass the Over's line and flip the sign for the Under.
    """
    if from_line is None or to_line is None or from_line == to_line:
        return 0.0
    sign = 1.0
    a, b = float(from_line), float(to_line)
    if kind == 'totals':
        a, b, sign = -a, -b, 1.0  # a lower Over line is like a bigger spread
    if b < a:
        a, b, sign = b, a, -sign
    freq = _margin_p if kind == 'spreads' else (lambda n: _total_p(-n))
    shift = 0.0
    x = a
    while x < b - 1e-9:
        nxt = x + 0.5
        # Each half-point step either lands on an integer (loss -> push) or leaves one (push -> win).
        k = nxt if _is_int(nxt) else x
        shift += freq(k) / 2
        x = nxt
    return sign * shift


def american_to_decimal(o):
    o = float(o)
    return 1 + o / 100 if o > 0 else 1 + 100 / -o


def implied(o):
    return 1 / american_to_decimal(o)


def fair_american(p):
    if p is None or p <= 0 or p >= 1:
        return None
    return round(-100 * p / (1 - p)) if p >= .5 else round(100 * (1 - p) / p)


def devig_power(pa, pb):
    """Power devig: find k with pa^k + pb^k = 1. Trims more juice from longshots than favourites."""
    if pa + pb <= 1:
        return pa / (pa + pb), pb / (pa + pb)
    lo, hi = 1.0, 10.0
    for _ in range(60):
        k = (lo + hi) / 2
        if pa ** k + pb ** k > 1:
            lo = k
        else:
            hi = k
    a, b = pa ** k, pb ** k
    return a / (a + b), b / (a + b)


def _weight(book_key):
    return BOOK_WEIGHTS.get(book_key, 0.1)


def _team(x):
    return TEAM.get(str(x or '').strip().upper(), x)


def _offers(event):
    """Flatten an Odds API event into two-sided offers: one per book per market per line."""
    home, away = event.get('home_team'), event.get('away_team')
    out = []
    lays = {}
    for b in event.get('bookmakers', []):
        for m in b.get('markets', []):
            if m.get('key') == 'h2h_lay':
                lays[b.get('key')] = {o.get('name'): o.get('price') for o in m.get('outcomes', [])}
    for b in event.get('bookmakers', []):
        key, title = b.get('key'), b.get('title') or b.get('key')
        for m in b.get('markets', []):
            mk = m.get('key')
            outs = m.get('outcomes', [])
            if mk in ('h2h', 'spreads'):
                d = {o.get('name'): o for o in outs}
                if home not in d or away not in d:
                    continue
                a, bb = d[home], d[away]
                sides = (home, away)
                line = a.get('point') if mk == 'spreads' else None
                if mk == 'spreads' and (line is None or bb.get('point') is None or float(line) != -float(bb.get('point'))):
                    continue
            elif mk == 'totals':
                d = {o.get('name'): o for o in outs}
                if 'Over' not in d or 'Under' not in d or d['Over'].get('point') != d['Under'].get('point'):
                    continue
                a, bb = d['Over'], d['Under']
                sides = ('Over', 'Under')
                line = a.get('point')
            else:
                continue
            try:
                pa, pb = float(a['price']), float(bb['price'])
            except (KeyError, TypeError, ValueError):
                continue
            hold = implied(pa) + implied(pb) - 1
            # Exchanges quoting back and lay: the back/lay gap is the real bid-ask width.
            if mk == 'h2h' and key in lays and lays[key].get(home) and lays[key].get(away):
                try:
                    hold = max(hold, implied(pa) - implied(float(lays[key][home])),
                               implied(pb) - implied(float(lays[key][away])))
                except (TypeError, ValueError, ZeroDivisionError):
                    pass
            fa, fb = devig_power(implied(pa), implied(pb))
            out.append({'book': key, 'title': title, 'market': mk, 'line': None if line is None else float(line),
                        'sides': sides, 'prices': (pa, pb), 'fair': (fa, fb), 'hold': hold,
                        'weight': _weight(key), 'exchange': key in EXCHANGES,
                        'last_update': m.get('last_update') or b.get('last_update')})
    return out


def _liquidity_weight(o):
    """Down-weight wide markets. On exchanges a tight two-way price is the visible sign of liquidity."""
    h = max(0.0, o['hold'])
    if o['exchange']:
        return 1.0 if h <= .02 else .75 if h <= .04 else .45 if h <= .07 else .2
    return 1.0 if h <= .035 else .85 if h <= .05 else .65


def _shift_to(o, ref_line):
    """Fair probability of side A from offer o, moved to the reference line."""
    fa = o['fair'][0]
    if o['market'] == 'h2h' or o['line'] == ref_line:
        return fa
    fa += _line_value_shift(o['market'], o['line'], ref_line)
    return min(.99, max(.01, fa))


def _consensus(offers, ref_line):
    sharp = [o for o in offers if o['weight'] >= SHARP_MIN_WEIGHT]
    pool = sharp or offers
    num = den = 0.0
    for o in pool:
        w = o['weight'] * _liquidity_weight(o)
        num += w * _shift_to(o, ref_line)
        den += w
    if not den:
        return None
    return {'fair_a': num / den, 'sharp': bool(sharp), 'pool': pool}


def _model_prob(market, side_index, line, g):
    """Football model's chance for side A (home/Over) at this line, or None."""
    if not g:
        return None
    try:
        if market == 'h2h':
            hp = float(g['home_win_prob'])
            return hp
        if market == 'spreads':
            fair = g.get('adjusted_fair_home_spread', g.get('fair_home_spread'))
            mu = -float(fair)  # expected home margin
            return 1 - NormalDist(mu, MARGIN_SD).cdf(-float(line))
        if market == 'totals' and g.get('projected_total') is not None:
            return 1 - NormalDist(float(g['projected_total']), TOTAL_SD).cdf(float(line))
    except (KeyError, TypeError, ValueError):
        return None
    return None


def _push_prob(market, line):
    if market == 'spreads' and _is_int(line):
        return _margin_p(line)
    if market == 'totals' and _is_int(line):
        return _total_p(line)
    return 0.0


def kelly_full(p_win, p_push, dec):
    b = dec - 1
    p_loss = 1 - p_win - p_push
    if b <= 0 or p_win + p_loss <= 0:
        return 0.0
    return max(0.0, (b * p_win - p_loss) / (b * (p_win + p_loss)))


def _label(market, side, line):
    if market == 'h2h':
        return f'{side} ML'
    if market == 'spreads':
        return f'{side} {line:+g}'
    return f'{side} {line:g}'


def _evaluate_market(event, market, offers, model_game, s):
    """All +EV bets for one game market (both sides, every line offered at your books)."""
    if not offers:
        return []
    ref = max(offers, key=lambda o: (o['weight'] * _liquidity_weight(o), -o['hold']))
    ref_line = ref['line']
    cons = _consensus(offers, ref_line)
    if not cons:
        return []
    sharp_offers = [o for o in cons['pool'] if cons['sharp']]
    bets = []
    for side_i in (0, 1):
        for o in offers:
            if o['book'] not in s['my_books']:
                continue
            side = o['sides'][side_i]
            line = o['line']
            side_line = None if line is None else (line if (side_i == 0 or market == 'totals') else -line)
            # Market fair probability for this side at this book's line.
            p_a = cons['fair_a'] + (0 if market == 'h2h' else _line_value_shift(market, ref_line, line))
            p_mkt = p_a if side_i == 0 else 1 - p_a
            p_mod_a = _model_prob(market, side_i, line, model_game)
            p_mod = None if p_mod_a is None else (p_mod_a if side_i == 0 else 1 - p_mod_a)
            w = s['model_weight'] if p_mod is not None else 0.0
            p_true = (1 - w) * p_mkt + w * p_mod if p_mod is not None else p_mkt
            p_push = _push_prob(market, side_line if market == 'spreads' else line)
            p_win = max(0.0, p_true - p_push / 2)
            price = o['prices'][side_i]
            dec = american_to_decimal(price)
            ev = p_win * (dec - 1) - (1 - p_win - p_push)
            if ev < s['min_show_ev']:
                continue

            # ---- confidence multipliers ----
            mult, why = 1.0, []
            ref_hold = ref['hold']
            width = 1.0 if ref_hold <= .03 else .85 if ref_hold <= .045 else .7 if ref_hold <= .06 else .5
            spread_sharp = [(_shift_to(x, ref_line)) for x in sharp_offers]
            disagreement = (max(spread_sharp) - min(spread_sharp)) if len(spread_sharp) >= 2 else 0
            if disagreement > .03:
                width *= .85
            mult *= width
            why.append(f'Market width ×{width:.2f} (hold {ref_hold:.1%} at {ref["title"]}'
                       + (f', sharp books {disagreement:.1%} apart' if disagreement > .03 else '') + ')')

            same_line = [x for x in offers if x['line'] == line]
            best_a = max(same_line, key=lambda x: american_to_decimal(x['prices'][0]))
            best_b = max(same_line, key=lambda x: american_to_decimal(x['prices'][1]))
            arb = implied(best_a['prices'][0]) + implied(best_b['prices'][1])
            crossed = arb < 1 and best_a['book'] != best_b['book']
            if crossed:
                mult *= 1.25
                why.append(f'Crossed market ×1.25 ({best_a["title"]} {best_a["prices"][0]:+g} vs {best_b["title"]} {best_b["prices"][1]:+g}, {1 - arb:.1%} arb)')

            activity = 1.0 if market in GAME_MARKETS else .5
            try:
                kick = datetime.fromisoformat(event['commence_time'].replace('Z', '+00:00'))
                days = (kick - datetime.now(timezone.utc)).total_seconds() / 86400
            except (KeyError, ValueError, AttributeError):
                days = 0
            if days > 5:
                activity *= .8
            if activity != 1.0:
                notes = (['thin prop market'] if market not in GAME_MARKETS else []) + (['early-week line, less money in yet'] if days > 5 else [])
                why.append(f'Market activity ×{activity:.2f} ({", ".join(notes)})')
            mult *= activity

            beats = 0
            others = [x for x in sharp_offers if x['book'] != o['book']]
            for x in others:
                pa = _shift_to(x, ref_line) + (0 if market == 'h2h' else _line_value_shift(market, ref_line, line))
                pside = pa if side_i == 0 else 1 - pa
                pw = max(0.0, pside - p_push / 2)
                if pw * (dec - 1) - (1 - pw - p_push) > 0:
                    beats += 1
            all_sharp = len(others) >= 2 and beats == len(others)
            if all_sharp:
                mult *= s['all_sharp_mult']
                why.append(f'+EV against all {len(others)} sharp books ×{s["all_sharp_mult"]:g}')
            elif others:
                why.append(f'+EV against {beats} of {len(others)} sharp books')
            if not cons['sharp']:
                mult *= .5
                why.append('No sharp book or exchange in cache ×0.50 (fair line from soft books only)')

            if p_mod is not None:
                if p_mod >= p_mkt:
                    why.append(f'Football model agrees ({p_mod:.1%} vs market {p_mkt:.1%})')
                else:
                    mult *= 1.0 if s.get('profit_rules') else .75
                    why.append(f'Football model disagrees{"" if s.get("profit_rules") else " ×0.75"} ({p_mod:.1%} vs market {p_mkt:.1%})')

            mult = min(mult, s['max_mult'])
            k = kelly_full(p_win, p_push, dec)
            stake_pct = min(s['max_bet_pct'], k * s['kelly_fraction'] * mult)
            verdict = 'BET' if ev >= s['min_ev'] and cons['sharp'] and stake_pct > 0 else 'LEAN'
            if verdict == 'BET' and s.get('need_all_sharp') and not (len(others) >= s.get('min_sharp_books', 2) and beats == len(others)):
                verdict = 'LEAN'  # V6.2
                why.append(f'V6.2: needs +EV against every sharp book (at least {s.get("min_sharp_books", 2)}); this beats {beats} of {len(others)}')
            if verdict == 'BET' and s.get('max_game_ev') and ev > s['max_game_ev']:
                verdict = 'LEAN'  # V6.2
                why.append(f'V6.2: a {ev:.0%} edge on a game line is too big to trust (stale or bad price?). Check the line first')
            bets.append({
                'event_id': event.get('id'), 'commence_time': event.get('commence_time'),
                'game': f'{event.get("away_team")} @ {event.get("home_team")}',
                'market': market, 'bet': _label(market, side, side_line if market == 'spreads' else line),
                'home_team': event.get('home_team'), 'away_team': event.get('away_team'), 'selection': side,
                'line': side_line if market == 'spreads' else line, 'player': None,
                'book': o['title'], 'book_key': o['book'], 'price': price,
                'market_fair_prob': round(p_mkt, 4), 'market_fair_odds': fair_american(p_mkt),
                'model_prob': None if p_mod is None else round(p_mod, 4),
                'true_prob': round(p_true, 4), 'push_prob': round(p_push, 4),
                'ev': round(ev, 4), 'full_kelly': round(k, 4), 'multiplier': round(mult, 2),
                'stake_pct': round(stake_pct, 4), 'stake': round(stake_pct * s['bankroll'], 2),
                'verdict': verdict, 'crossed': crossed, 'all_sharp_ev': all_sharp,
                'reference_book': ref['title'], 'reference_line': ref_line,
                'sharp_books': sorted({x['title'] for x in sharp_offers}), 'why': why,
                'last_update': o['last_update'],
            })
    return bets


# V5.5 grades: 5/5 = good value AND a bet that wins often. A long shot can be +EV but can't be a top grade.
TIER_SIZE = 7                                          # Betting Board shows up to 7 picks per grade (V5.8)
BOARD_MIN_PRICE, BOARD_MAX_PRICE = -200, 250          # Betting Board only shows odds from -200 to +250 (V5.8)
# V6.0 profit rules (Betting Board only). Graded picks 11/15-11/30 showed: the model/projection blend was ~13 pts
# too optimistic, picks whose only edge came from the model lost, prop Overs lost, props against game script lost.
PROFIT_RULES = {'model_weight': 0.0, 'prop_model_weight': 0.0, 'kelly_fraction': .125, 'max_bet_pct': .015,
                'max_mult': 1.5, 'no_prop_overs': True, 'skip_script_against': True,
                # V6.1 (Zach 2026-12-09): props need 3%+ edge, the simulated model must agree with the side,
                # and only the markets where the new model beat the old one in the 2026 backtest are bet.
                'prop_min_ev': .03, 'require_model_agrees': True,
                'prop_focus': ('receiving_yards', 'receptions', 'rushing_yards', 'rushing_attempts'),
                # V6.2 (2026-12-24): game lines must be +EV against every sharp book (2+), game-line edges over 10%
                # are treated as bad/stale prices, and one game can hold at most 2.5% of bankroll across all its picks.
                'need_all_sharp': True, 'min_sharp_books': 2, 'max_game_ev': .10, 'game_cap_pct': .025}
TIER_MIN_WIN = {5: .45, 4: .36, 3: .26, 2: .16, 1: 0}  # win chance needed for each grade (+700 = 12.5% -> 1/5)
TIER_MIN_SCORE = {5: 60, 4: 48, 3: 36, 2: 0, 1: 0}


def win_prob(b):
    """Our best estimate of how often the bet wins (market fair line blended with model/projection)."""
    for k in ('true_prob', 'market_fair_prob'):
        if b.get(k) is not None:
            return float(b[k])
    return .5


def _grade_parts(b):
    why = ' '.join(b.get('why', []))
    p = win_prob(b)
    value_pts = min(max(b.get('ev', 0), 0) / .08, 1) * 30          # edge vs the sharp fair price
    win_pts = min(max((p - .15) / .45, 0), 1) * 30                 # 15% -> 0 pts, 60%+ -> 30 pts
    conf_pts = min(b.get('multiplier', 1) / 2, 1) * 15
    sharp_pts = 15 if b.get('all_sharp_ev') else 8 if b.get('sharp_books') else 0
    if b.get('profit_rules'):
        model_pts, disagrees = 5, False   # V6.0: model agreement didn't predict wins
    elif 'agrees' in why or 'backs it' in why:
        model_pts, disagrees = 10, False
    elif 'disagrees' in why or 'weaker than market' in why:
        model_pts, disagrees = 0, True
    else:
        model_pts, disagrees = 5, False
    extra = (4 if b.get('crossed') else 0) + (4 if 'Game script supports' in why else 0) - (4 if 'Game script works against' in why else 0) \
        + (4 if 'Defense supports' in why else 0) - (4 if 'Defense works against' in why else 0)
    score = value_pts + win_pts + conf_pts + sharp_pts + model_pts + extra - (5 if b.get('is_prop') else 0)
    # Highest grade this bet is allowed: needs the win chance, the score, and (for 5/5) the model on board.
    cap = 5
    while cap > 1 and (p < TIER_MIN_WIN[cap] or score < TIER_MIN_SCORE[cap] or (cap == 5 and disagrees)):
        cap -= 1
    if b.get('verdict') != 'BET':
        cap = min(cap, 2 if b.get('verdict') == 'LEAN' else 1)
    return round(score, 1), cap


def grade(b):
    """1 (riskiest) to 5 (best bet). 5/5 needs real value AND a good chance to win."""
    score, cap = _grade_parts(b)
    g = 5 if score >= 72 else 4 if score >= 60 else 3 if score >= 48 else 2 if score >= 36 else 1
    return min(g, cap), score


def assign_tiers(bets, size=TIER_SIZE):
    """Fill each grade with the best available bets, up to `size` per grade, best score first.
    A bet only goes as high as its cap allows; when a grade is full it drops to the next one.
    Bets that don't fit anywhere are left off the board."""
    count = {g: 0 for g in range(1, 6)}
    kept = []
    for b in sorted(bets, key=lambda b: (-b['grade_score'], -b['ev'])):
        g = b['grade_cap']
        while g >= 1 and count[g] >= size:
            g -= 1
        if g < 1:
            continue
        b['grade'] = g
        count[g] += 1
        kept.append(b)
    return kept


def _model_by_game(predictions):
    out = {}
    for g in predictions or []:
        out[(_team(g.get('away')), _team(g.get('home')))] = g
    return out


def _book_table(events):
    rows = {}
    for e in events:
        for o in _offers(e):
            r = rows.setdefault(o['book'], {'book': o['title'], 'key': o['book'], 'weight': o['weight'],
                                             'exchange': o['exchange'], 'sharp': o['weight'] >= SHARP_MIN_WEIGHT,
                                             'holds': [], 'markets': 0})
            r['holds'].append(o['hold'])
            r['markets'] += 1
    out = []
    for r in rows.values():
        h = r.pop('holds')
        r['avg_hold'] = round(sum(h) / len(h), 4)
        out.append(r)
    return sorted(out, key=lambda r: -r['weight'])


# ---------------- V5.1 player props (market-first, game script in the projection) ----------------
PROP_MARKETS = {'player_pass_yds': 'passing_yards', 'player_pass_attempts': 'passing_attempts',
                'player_pass_completions': 'passing_completions', 'player_pass_tds': 'passing_tds',
                'player_pass_interceptions': 'passing_interceptions', 'player_rush_yds': 'rushing_yards',
                'player_rush_attempts': 'rushing_attempts', 'player_receptions': 'receptions',
                'player_reception_yds': 'receiving_yards'}
PROP_LABEL = {'passing_yards': 'pass yds', 'passing_attempts': 'pass att', 'passing_completions': 'completions',
              'passing_tds': 'pass TDs', 'passing_interceptions': 'INTs', 'rushing_yards': 'rush yds',
              'rushing_attempts': 'rush att', 'receptions': 'receptions', 'receiving_yards': 'rec yds'}
PROP_SD = {'passing_yards': 45, 'passing_attempts': 5.5, 'passing_completions': 4.5, 'passing_tds': .85,
           'passing_interceptions': .75, 'rushing_yards': 18, 'rushing_attempts': 4, 'receptions': 1.7,
           'receiving_yards': 17}
PASS_SIDE = {'passing_yards', 'passing_attempts', 'passing_completions', 'passing_tds', 'passing_interceptions',
             'receptions', 'receiving_yards'}


def _pnorm(name):
    """Player name key that survives Jr./III/periods differences between the books and nflverse."""
    try:
        import news_injuries as ni
        return ni.norm(name)
    except Exception:
        return str(name or '').lower().strip()


def _prop_offers(event):
    """{(player, market, line): [offer,...]} from a cached props event, Over/Under pairs only."""
    groups = {}
    for b in event.get('bookmakers', []):
        for m in b.get('markets', []):
            mk = PROP_MARKETS.get(m.get('key'))
            if not mk:
                continue
            pairs = {}
            for o in m.get('outcomes', []):
                side = str(o.get('name') or '').lower()
                if side not in ('over', 'under') or o.get('point') is None or not o.get('description'):
                    continue
                pairs.setdefault((o['description'], float(o['point'])), {})[side] = o.get('price')
            for (player, line), pr in pairs.items():
                if 'over' not in pr or 'under' not in pr:
                    continue
                try:
                    po, pu = float(pr['over']), float(pr['under'])
                except (TypeError, ValueError):
                    continue
                fo, fu = devig_power(implied(po), implied(pu))
                groups.setdefault((player, mk, line), []).append({
                    'book': b.get('key'), 'title': b.get('title') or b.get('key'), 'market': mk, 'line': line,
                    'prices': (po, pu), 'fair': (fo, fu), 'hold': implied(po) + implied(pu) - 1,
                    'weight': _weight(b.get('key')), 'exchange': b.get('key') in EXCHANGES,
                    'last_update': m.get('last_update') or b.get('last_update')})
    return groups


def _prop_market_mean(groups, player, mk, sd):
    """Market-implied mean for a player stat from the best-supported line (sharp-weighted)."""
    best = None
    for (pl_, m, line), offers in groups.items():
        if pl_ != player or m != mk:
            continue
        sharp = [o for o in offers if o['weight'] >= SHARP_MIN_WEIGHT]
        pool = sharp or offers
        w = sum(o['weight'] * _liquidity_weight(o) for o in pool)
        p = sum(o['weight'] * _liquidity_weight(o) * o['fair'][0] for o in pool) / w
        score = (bool(sharp), w)
        if best is None or score > best[0]:
            best = (score, line, min(.97, max(.03, p)), bool(sharp), pool)
    if not best:
        return None
    _, line, p, sharp, pool = best
    # Over prob p at this line -> mean of a normal with the stat's spread.
    mean = line + sd * NormalDist().inv_cdf(p)
    return {'mean': mean, 'line': line, 'sharp': sharp, 'pool': pool}


def _over_prob(mk, line, mean, sd):
    try:
        import player_quality
        return player_quality.probability_over(mk, line, mean, sd)
    except Exception:
        return 1 - NormalDist(mean, max(sd, 1e-6)).cdf(line)


def _evaluate_props(event, groups, projections, s):
    try:
        import game_script
    except Exception:
        game_script = None
    bets = []
    for (player, mk, line), offers in groups.items():
        proj = projections.get((_pnorm(player), mk))
        # V5.9: no projection = small sample / new situation / not this week's player -> stay away.
        if not proj or proj.get('projection') is None:
            continue
        tier = proj.get('defense_tier') or 'UNKNOWN'
        sd = (proj or {}).get('sd') or PROP_SD[mk]
        mm = _prop_market_mean(groups, player, mk, sd)
        if not mm:
            continue
        p_mkt_over = 1 - NormalDist(mm['mean'], sd).cdf(line) if line != mm['line'] else \
            min(.97, max(.03, sum(o['weight'] * _liquidity_weight(o) * o['fair'][0] for o in mm['pool']) /
                         sum(o['weight'] * _liquidity_weight(o) for o in mm['pool'])))
        p_mod_over = _over_prob(mk, line, proj['projection'], sd) if proj and proj.get('projection') is not None else None
        if proj.get('sim_q'):
            try:
                import prop_sim
                p_mod_over = prop_sim.prob_over(proj['sim_q'], line)  # V6.1: 10,000 simulated games
            except Exception:
                pass
        if s.get('prop_focus') and mk not in s['prop_focus']:
            continue  # V6.1: focus markets only on the Betting Board
        script = None
        if game_script and proj and proj.get('team'):
            try:
                script = game_script.script_for(proj['team'])
            except Exception:
                script = None
        ref = max(mm['pool'], key=lambda o: (o['weight'] * _liquidity_weight(o), -o['hold']))
        sharp_others_all = [o for o in offers if o['weight'] >= SHARP_MIN_WEIGHT]
        for side_i, side in ((0, 'Over'), (1, 'Under')):
            if s.get('prop_side') and side != s['prop_side']:
                continue
            if side == 'Over' and tier in ('ELITE', 'STINGY'):
                continue  # V5.9: never bet an over into a stingy defense
            if side == 'Over' and s.get('no_prop_overs'):
                continue  # V6.0: prop Overs lost money
            p_mkt = p_mkt_over if side_i == 0 else 1 - p_mkt_over
            p_mod = None if p_mod_over is None else (p_mod_over if side_i == 0 else 1 - p_mod_over)
            if s.get('require_model_agrees') and (p_mod is None or p_mod < p_mkt):
                continue  # V6.1: the simulated model has to like this side at least as much as the sharp market
            w = s['prop_model_weight'] if p_mod is not None else 0.0
            p_true = (1 - w) * p_mkt + w * p_mod if p_mod is not None else p_mkt
            for o in offers:
                if o['book'] not in s['my_books']:
                    continue
                price = o['prices'][side_i]
                dec = american_to_decimal(price)
                ev = p_true * (dec - 1) - (1 - p_true)
                if ev < s['min_show_ev']:
                    continue
                mult, why = 1.0, []
                h = ref['hold']
                width = 1.0 if h <= .045 else .85 if h <= .06 else .7 if h <= .08 else .5
                mult *= width
                why.append(f'Market width ×{width:.2f} (hold {h:.1%} at {ref["title"]})')
                best_o = max(offers, key=lambda x: american_to_decimal(x['prices'][0]))
                best_u = max(offers, key=lambda x: american_to_decimal(x['prices'][1]))
                arb = implied(best_o['prices'][0]) + implied(best_u['prices'][1])
                crossed = arb < 1 and best_o['book'] != best_u['book']
                if crossed:
                    mult *= 1.25
                    why.append(f'Crossed market ×1.25 ({best_o["title"]} over {best_o["prices"][0]:+g} vs {best_u["title"]} under {best_u["prices"][1]:+g})')
                mult *= .5
                why.append('Market activity ×0.50 (player props are thin markets)')
                others = [x for x in sharp_others_all if x['book'] != o['book']]
                beats = sum(1 for x in others if x['fair'][side_i] * (dec - 1) - (1 - x['fair'][side_i]) > 0)
                all_sharp = len(others) >= 2 and beats == len(others)
                if all_sharp:
                    mult *= s['all_sharp_mult']
                    why.append(f'+EV against all {len(others)} sharp books ×{s["all_sharp_mult"]:g}')
                if not mm['sharp']:
                    mult *= .5
                    why.append('No sharp book or exchange priced this prop ×0.50')
                if p_mod is not None:
                    if p_mod >= p_mkt:
                        why.append(f'Projection backs it: {proj["projection"]:.1f} vs line {line:g} ({p_mod:.0%} vs market {p_mkt:.0%})')
                    else:
                        mult *= 1.0 if s.get('profit_rules') else .75
                        why.append(f'Projection weaker than market{"" if s.get("profit_rules") else " ×0.75"}: {proj["projection"]:.1f} vs line {line:g} ({p_mod:.0%} vs market {p_mkt:.0%})')
                if script:
                    vol = script['pass_mult'] if mk in PASS_SIDE else (script['plays_mult'] if proj.get('position') == 'QB' else script['rush_mult'])
                    helps = (vol > 1.02 and side == 'Over') or (vol < .98 and side == 'Under')
                    hurts = (vol > 1.02 and side == 'Under') or (vol < .98 and side == 'Over')
                    gs_txt = (f"{script['team']} expected to {'trail' if script['expected_margin'] < 0 else 'lead'} by "
                              f"{abs(script['expected_margin']):.1f}: {'pass' if mk in PASS_SIDE else 'run'} volume ×{vol:.2f}")
                    if helps:
                        mult *= 1.1
                        why.append(f'Game script supports ×1.10 ({gs_txt})')
                    elif hurts:
                        if s.get('skip_script_against'):
                            continue  # V6.0: props against game script lost
                        mult *= .8
                        why.append(f'Game script works against ×0.80 ({gs_txt})')
                    else:
                        why.append(f'Game script neutral ({gs_txt})')
                dnote = proj.get('defense_note') or ''
                if side == 'Under' and tier in ('ELITE', 'STINGY'):
                    dm = 1.25 if tier == 'ELITE' else 1.15
                    mult *= dm
                    why.append(f'Defense supports ×{dm:.2f} ({dnote})')
                elif tier == 'SOFT':
                    dm = 1.10 if side == 'Over' else .85
                    mult *= dm
                    why.append(f'Defense {"supports" if side == "Over" else "works against"} ×{dm:.2f} ({dnote})')
                mult = min(mult, s['max_mult'])
                k = kelly_full(p_true, 0.0, dec)
                stake_pct = min(s['max_bet_pct'], k * s['kelly_fraction'] * mult)
                verdict = ('BET' if ev >= max(s['min_ev'], s.get('prop_min_ev', 0)) and stake_pct > 0 and (mm['sharp'] or p_mod is not None)
                           else 'LEAN' if ev > 0 else 'PASS')
                bets.append({
                    'event_id': event.get('id'), 'commence_time': event.get('commence_time'),
                    'game': f'{event.get("away_team")} @ {event.get("home_team")}', 'market': mk,
                    'bet': f'{player} {side} {line:g} {PROP_LABEL[mk]}', 'book': o['title'], 'book_key': o['book'],
                    'home_team': event.get('home_team'), 'away_team': event.get('away_team'), 'selection': side,
                    'line': line, 'player': player, 'player_team': (proj or {}).get('team'),
                    'price': price, 'market_fair_prob': round(p_mkt, 4), 'market_fair_odds': fair_american(p_mkt),
                    'model_prob': None if p_mod is None else round(p_mod, 4), 'projection': None if not proj else proj.get('projection'),
                    'true_prob': round(p_true, 4), 'push_prob': 0.0, 'ev': round(ev, 4), 'full_kelly': round(k, 4),
                    'multiplier': round(mult, 2), 'stake_pct': round(stake_pct, 4),
                    'stake': round(stake_pct * s['bankroll'], 2), 'verdict': verdict, 'crossed': crossed,
                    'all_sharp_ev': all_sharp, 'reference_book': ref['title'], 'reference_line': mm['line'],
                    'sharp_books': sorted({x['title'] for x in sharp_others_all}), 'why': why,
                    'game_script': script['label'] if script else None, 'last_update': o['last_update'], 'is_prop': True,
                    'defense_tier': tier, 'defense_note': proj.get('defense_note'),
                    'role': proj.get('role'), 'snap_share': proj.get('snap_share_l3'), 'model_version': 'V6.1',
                    'model_projection': proj.get('model_projection'), 'old_projection': proj.get('old_projection'),
                    'dedupe_key': (event.get('id'), mk, player, side),  # one line per player/side: the best EV
                })
    return bets


def _cap_game_exposure(bets, s):
    """V6.2: picks on one game move together, so treat them as one bet: max game_cap_pct of bankroll per game.
    Bets come in best-first order, so the best picks keep their stake and later ones shrink or drop to LEAN."""
    cap = float(s.get('game_cap_pct') or 0)
    if cap <= 0:
        return
    used = {}
    for b in bets:
        if b.get('verdict') != 'BET':
            continue
        key = b.get('event_id') or b.get('game')
        room = cap - used.get(key, 0.0)
        if room < .001:
            b['verdict'] = 'LEAN'
            b['why'] = list(b.get('why') or []) + [f'V6.2: this game already has {used.get(key, 0):.1%} of bankroll on it (max {cap:.1%} per game)']
            continue
        if b['stake_pct'] > room:
            b['why'] = list(b.get('why') or []) + [f'V6.2: stake cut from {b["stake_pct"]:.2%} to {room:.2%} (max {cap:.1%} per game)']
            b['stake_pct'] = round(room, 4)
            b['stake'] = round(room * s['bankroll'], 2)
        used[key] = used.get(key, 0.0) + b['stake_pct']


def board(predictions=None, bankroll=1000, kelly_fraction=.25, model_weight=.15, min_ev=.02,
          max_bet_pct=.03, all_sharp_mult=2.0, max_mult=2.5, my_books=None, payload=None,
          prop_rows=None, prop_payloads=None, prop_model_weight=.35, min_show_ev=.005, prop_side=None,
          game_markets=True, tier_size=None, min_price=None, max_price=None, profit_rules=False):
    """Build the betting board from cached game odds plus (optional) model predictions."""
    payload = payload if payload is not None else odds_feed.featured()
    s = {'bankroll': float(bankroll), 'kelly_fraction': float(kelly_fraction), 'model_weight': float(model_weight),
         'min_ev': float(min_ev), 'min_show_ev': float(min_show_ev), 'prop_side': prop_side, 'max_bet_pct': float(max_bet_pct),
         'all_sharp_mult': float(all_sharp_mult), 'max_mult': float(max_mult),
         'prop_model_weight': float(prop_model_weight), 'my_books': set(my_books or DEFAULT_MY_BOOKS)}
    if profit_rules:
        r = PROFIT_RULES
        s.update({'model_weight': r['model_weight'], 'prop_model_weight': r['prop_model_weight'],
                  'kelly_fraction': min(s['kelly_fraction'], r['kelly_fraction']),
                  'max_bet_pct': min(s['max_bet_pct'], r['max_bet_pct']), 'max_mult': min(s['max_mult'], r['max_mult']),
                  'no_prop_overs': r['no_prop_overs'], 'skip_script_against': r['skip_script_against'], 'profit_rules': True,
                  'prop_min_ev': r.get('prop_min_ev', 0), 'require_model_agrees': r.get('require_model_agrees', False),
                  'prop_focus': r.get('prop_focus'), 'need_all_sharp': r.get('need_all_sharp', False),
                  'min_sharp_books': r.get('min_sharp_books', 0), 'max_game_ev': r.get('max_game_ev'),
                  'game_cap_pct': r.get('game_cap_pct')})
    if not payload.get('ok'):
        return {'status': payload.get('status', 'NOT_FETCHED'), 'message': payload.get('message'),
                'bets': [], 'books': [], 'settings': {**s, 'my_books': sorted(s['my_books'])}}
    now = datetime.now(timezone.utc)
    events = []
    for e in payload.get('data') or []:
        try:
            if datetime.fromisoformat(e['commence_time'].replace('Z', '+00:00')) <= now:
                continue  # started games: pregame prices only
        except (KeyError, ValueError, AttributeError):
            continue
        events.append(e)
    models = _model_by_game(predictions)
    bets = []
    for e in events:
        g = models.get((e.get('away_team'), e.get('home_team')))
        offers = _offers(e)
        for mk in (GAME_MARKETS if game_markets else ()):
            bets += _evaluate_market(e, mk, [o for o in offers if o['market'] == mk], g, s)
    projections = {}
    for r in prop_rows or []:
        if r.get('player') and r.get('market') and r.get('projection') is not None:
            projections.setdefault((_pnorm(r['player']), r['market']), r)
    live_ids = {e.get('id') for e in events}
    prop_events = 0
    for pp in prop_payloads or []:
        ev_ = (pp or {}).get('data') if (pp or {}).get('ok') else None
        if not isinstance(ev_, dict) or ev_.get('id') not in live_ids:
            continue
        prop_events += 1
        bets += _evaluate_props(ev_, _prop_offers(ev_), projections, s)
    # One row per bet+line: keep the best price across your books.
    best = {}
    for b in bets:
        k = b.get('dedupe_key') or (b['event_id'], b['market'], b['bet'])
        if k not in best or b['ev'] > best[k]['ev']:
            best[k] = b
    for b in best.values():
        if profit_rules:
            b['profit_rules'] = True
        b['grade'], b['grade_score'] = grade(b)
        b['grade_cap'] = _grade_parts(b)[1]
        b['win_prob'] = round(win_prob(b), 4)
    bets = list(best.values())
    if min_price is not None or max_price is not None:
        lo = -1e9 if min_price is None else float(min_price)
        hi = 1e9 if max_price is None else float(max_price)
        bets = [b for b in bets if b.get('price') is not None and lo <= float(b['price']) <= hi]
    if tier_size:
        bets = assign_tiers(bets, tier_size)
    bets = sorted(bets, key=lambda b: (-b['grade'], -b['grade_score'], -b['ev']))
    if profit_rules and s.get('game_cap_pct'):
        _cap_game_exposure(bets, s)  # V6.2
    books = _book_table(events)
    requested = [b.strip() for b in ODDS_BOOKMAKERS.split(',') if b.strip()]
    present = {b['key'] for b in books}
    return {
        'status': 'CACHED', 'odds_fetched_at': payload.get('fetched_at'), 'games': len(events),
        'model_games': sum(1 for e in events if (e.get('away_team'), e.get('home_team')) in models),
        'bets': bets, 'books': books, 'prop_games': prop_events,
        'missing_sharp': [k for k in requested if _weight(k) >= SHARP_MIN_WEIGHT and k not in present],
        'total_stake': round(sum(b['stake'] for b in bets if b['verdict'] == 'BET'), 2),
        'tier_size': tier_size, 'price_range': [min_price, max_price], 'tier_counts': {g: sum(1 for b in bets if b['grade'] == g) for g in range(5, 0, -1)},
        'settings': {**s, 'my_books': sorted(s['my_books'])},
        'profit_rules': bool(profit_rules),
        'profit_rules_note': ('V6.1 rules on: sharp-market odds only, 2%+ edge (props 3%+, starters only, model must agree, '
                              'rec yds/receptions/rush yds/rush att only), no prop Overs, no props against game script, '
                              '1/8 Kelly, max 1.5% per bet. V6.2: game lines must beat every sharp book (2+) with an edge '
                              'under 10%; max 2.5% of bankroll on any one game') if profit_rules else None,
    }


def implied_lines(payload=None):
    """Market-implied home spread and game total per game, from the sharp books when present.

    Returns {(away_full, home_full): {'home_spread', 'total', 'home_points', 'away_points', 'source'}}.
    """
    payload = payload if payload is not None else odds_feed.featured()
    out = {}
    if not payload.get('ok'):
        return out
    for e in payload.get('data') or []:
        offers = _offers(e)
        row = {}
        for mk in ('spreads', 'totals'):
            os_ = [o for o in offers if o['market'] == mk]
            sharp = [o for o in os_ if o['weight'] >= SHARP_MIN_WEIGHT]
            pool = sharp or os_
            if not pool:
                continue
            den = sum(o['weight'] * _liquidity_weight(o) for o in pool)
            row[mk] = sum(o['weight'] * _liquidity_weight(o) * o['line'] for o in pool) / den
            row[mk + '_src'] = 'sharp books' if sharp else 'soft books only'
        if 'spreads' in row and 'totals' in row:
            s, t = row['spreads'], row['totals']
            out[(e.get('away_team'), e.get('home_team'))] = {
                'home_spread': round(s, 1), 'total': round(t, 1),
                'home_points': round(t / 2 - s / 2, 1), 'away_points': round(t / 2 + s / 2, 1),
                'source': f"market ({row['spreads_src']})", 'commence_time': e.get('commence_time')}
    return out
