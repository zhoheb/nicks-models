"""V6.2 Parlay tab (Zach 2026-12-24): the safest bets to put in a parlay, from cached odds only (no API credits).

"Safest" = most likely to win. The win chance comes from the sharp books and exchanges (devigged, same fair
line as the Betting Board), NOT from the football model: the V6.0 check of 654 graded picks showed the model's
chances ran ~13 points too high. The model and prop projection are shown next to it as a second opinion.
Every leg also shows whether its price is fair (EV at the best parlay book vs the sharp fair line).

Rules:
- Only books that take parlays (exchanges such as Novig, ProphetX, Kalshi and Betfair are left out).
- Props follow the V6.0/V6.1 board rules: no prop Overs, no props against the game script, simulated
  projection must agree with the side, focus markets only.
- Suggested parlays use one leg per game, because legs from the same game move together and multiplying
  their chances overstates how often the parlay hits.
"""
import itertools
from datetime import datetime

import market_engine as me

NO_PARLAY_BOOKS = set(me.EXCHANGES) | {'pinnacle', 'betonlineag'}  # exchanges/offshore sharp refs: not your parlay books
DEFAULT_MIN_WIN = .62
MIN_PRICE = -600          # heavier favorites add almost nothing to the payout
MIN_EV = -.06             # leave out legs whose price is far worse than the fair line
SIZES = (2, 3, 4, 5)
POOL = 14                 # best legs searched when building suggested parlays


def _dec(p):
    return me.american_to_decimal(p)


def _american(dec):
    if dec <= 1:
        return None
    return round((dec - 1) * 100) if dec >= 2 else round(-100 / (dec - 1))


def _price_note(ev):
    if ev >= 0:
        return 'GOOD', 'Price beats the sharp fair line'
    if ev >= -.025:
        return 'FAIR', 'Normal sportsbook juice'
    return 'PRICEY', 'Price is worse than the sharp fair line (extra juice)'


def _safety(p):
    return 'A' if p >= .75 else 'B' if p >= .68 else 'C'


def legs(preds, odds, prop_rows, prop_payloads, my_books=None, min_win=DEFAULT_MIN_WIN):
    books = [b for b in (my_books or me.DEFAULT_MY_BOOKS) if b not in NO_PARLAY_BOOKS]
    rows = {}
    for bk in books:
        d = me.board(preds, payload=odds, prop_rows=prop_rows, prop_payloads=prop_payloads, my_books=[bk],
                     min_show_ev=-.5, profit_rules=True, kelly_fraction=.125)
        for b in d.get('bets', []):
            if b.get('price') is None:
                continue
            k = (b['event_id'], b['market'], b['bet'])
            r = rows.get(k)
            if r is None:
                p_win = max(0.0, float(b['market_fair_prob']) - float(b.get('push_prob') or 0) / 2)
                r = rows[k] = {
                    'key': '|'.join(str(x) for x in k), 'event_id': b['event_id'], 'game': b['game'],
                    'commence_time': b['commence_time'], 'market': b['market'], 'bet': b['bet'],
                    'is_prop': bool(b.get('is_prop')), 'player': b.get('player'),
                    'win_prob': round(p_win, 4), 'push_prob': b.get('push_prob') or 0,
                    'fair_odds': b.get('market_fair_odds'), 'model_prob': b.get('model_prob'),
                    'projection': b.get('projection'), 'sharp_books': b.get('sharp_books') or [],
                    'game_script': b.get('game_script'), 'defense_tier': b.get('defense_tier'), 'prices': {}}
            r['prices'][b['book']] = b['price']
    out = []
    for r in rows.values():
        best_book = max(r['prices'], key=lambda x: _dec(r['prices'][x]))
        price = r['prices'][best_book]
        p, push = r['win_prob'], r['push_prob']
        ev = p * (_dec(price) - 1) - (1 - p - push)
        if p < min_win or price < MIN_PRICE or ev < MIN_EV:
            continue
        tag, note = _price_note(ev)
        why = [f"Sharp books make this {p:.0%} to win (fair {me.fair_american(p):+d})" if me.fair_american(p) else f"Sharp books make this {p:.0%}"]
        if r['model_prob'] is not None:
            mp = float(r['model_prob'])
            what = 'Projection' if r['is_prop'] else 'Football model'
            why.append(f"{what} {'agrees' if mp >= p else 'is less sure'}: {mp:.0%}" + (f" (proj {r['projection']})" if r['projection'] is not None else ''))
        if push:
            why.append(f"{push:.0%} chance of a push (leg drops out of the parlay)")
        if r['defense_tier'] in ('ELITE', 'STINGY'):
            why.append(f"Faces a {r['defense_tier'].lower()} defense")
        if r['game_script']:
            why.append(f"Game script: {r['game_script']}")
        if not r['sharp_books']:
            why.append('No sharp book priced it: chance comes from soft books only')
        r.update({'best_book': best_book, 'price': price, 'decimal': round(_dec(price), 4), 'ev': round(ev, 4),
                  'price_tag': tag, 'price_note': note, 'safety': _safety(p), 'why': why,
                  'model_agrees': None if r['model_prob'] is None else float(r['model_prob']) >= p})
        out.append(r)
    out.sort(key=lambda r: (-r['win_prob'], -r['ev']))
    return out, books


def _combo(legs_):
    chance = 1.0
    for l in legs_:
        chance *= l['win_prob'] + l['push_prob']  # a push drops the leg but keeps the ticket alive
    # Same-book pricing: a parlay is placed at one book, so find the book with every leg and the best payout.
    books = set.intersection(*(set(l['prices']) for l in legs_))
    by_book = {}
    for bk in books:
        dec = 1.0
        for l in legs_:
            dec *= _dec(l['prices'][bk])
        by_book[bk] = dec
    if not by_book:
        return None
    best = max(by_book, key=by_book.get)
    dec = by_book[best]
    hit = 1.0
    for l in legs_:
        hit *= l['win_prob']
    return {'legs': [l['key'] for l in legs_], 'bets': [l['bet'] for l in legs_], 'games': [l['game'] for l in legs_],
            'book': best, 'price': _american(dec), 'decimal': round(dec, 3),
            'other_books': {b: _american(v) for b, v in sorted(by_book.items(), key=lambda x: -x[1]) if b != best},
            'hit_prob': round(hit, 4), 'fair_price': _american(1 / hit) if hit > 0 else None,
            'ev': round(hit * dec - 1, 4)}


def suggestions(legs_):
    """Safest and best-priced parlay of each size, one leg per game."""
    pool, seen = [], set()
    for l in legs_:
        if l['event_id'] in seen:
            continue  # one leg per game: the safest leg of each game
        seen.add(l['event_id'])
        pool.append(l)
    pool = pool[:POOL]
    out = []
    for n in SIZES:
        if len(pool) < n:
            break
        safest = _combo(pool[:n])
        if not safest:
            continue
        safest['kind'] = 'SAFEST'
        out.append({'size': n, **safest})
        best = None
        for c in itertools.combinations(pool, n):
            x = _combo(list(c))
            if not x or x['hit_prob'] < safest['hit_prob'] * .85:
                continue
            if best is None or x['ev'] > best['ev']:
                best = x
        if best and best['legs'] != safest['legs'] and best['ev'] > safest['ev'] + .005:
            best['kind'] = 'BEST PRICE'
            out.append({'size': n, **best})
    return out


def report(preds, odds, prop_rows, prop_payloads, my_books=None, min_win=DEFAULT_MIN_WIN, model_note=None, prop_note=None):
    if not odds.get('ok'):
        return {'status': odds.get('status', 'NOT_FETCHED'), 'legs': [], 'parlays': []}
    lg, books = legs(preds, odds, prop_rows, prop_payloads, my_books, min_win)
    return {'status': 'CACHED', 'odds_fetched_at': odds.get('fetched_at'), 'books': books, 'min_win': min_win,
            'legs': lg, 'parlays': suggestions(lg), 'model_note': model_note, 'prop_note': prop_note,
            'games': len({l['event_id'] for l in lg}),
            'rules': ['Win chance = sharp books and exchanges, devigged (not the football model, which ran ~13 points too high in the V6.0 check).',
                      'Only books that take parlays. One leg per game in the suggested parlays.',
                      'Props: no Overs, nothing against the game script, projection must agree (V6.0/V6.1 rules).',
                      f'Legs need at least {min_win:.0%} to win, odds no shorter than {MIN_PRICE}, and a price no more than {abs(MIN_EV):.0%} worse than fair.']}


def register(app, board_inputs, books_fn, num_fn):
    """Adds /api/parlay-legs to the dashboard. Called from app.py."""
    from flask import jsonify, request

    @app.get('/api/parlay-legs')
    def parlay_legs_api():
        try:
            preds, model_note, odds, pp, pr, prop_note = board_inputs(True, True, request.args.get('all_weeks') == '1')
            d = report(preds, odds, pr, pp, books_fn(), num_fn('min_win', DEFAULT_MIN_WIN), model_note, prop_note)
            return jsonify({'ok': True, 'source': 'NFL Edge V6.2 parlay legs', 'observed_at': datetime.utcnow().isoformat() + 'Z', 'data': d})
        except Exception as e:
            return jsonify({'ok': False, 'message': str(e), 'data': {'legs': [], 'parlays': []}}), 500
