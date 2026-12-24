"""Print the V5.1 betting board in Terminal. Reads cached odds only (no Odds API credits).

    python3 backend/betting_board.py --bankroll 1000
    python3 backend/betting_board.py --bankroll 1000 --kelly 0.25 --no-model
"""
import argparse
from urllib.parse import urlencode

p = argparse.ArgumentParser(description='Market-first betting board from cached odds.')
p.add_argument('--bankroll', type=float, default=1000)
p.add_argument('--kelly', type=float, default=.25, help='Kelly fraction (0.25 = quarter Kelly)')
p.add_argument('--model-weight', type=float, default=.15, help='How much the football model counts on game lines (0 to 1)')
p.add_argument('--prop-model-weight', type=float, default=.35, help='How much player projections count on props (0 to 1)')
p.add_argument('--min-ev', type=float, default=.02)
p.add_argument('--max-bet', type=float, default=.03, help='Largest single bet as a share of bankroll')
p.add_argument('--books', default='', help='Books you can bet at, comma separated (default: US books + exchanges)')
p.add_argument('--no-model', action='store_true')
p.add_argument('--no-props', action='store_true')
p.add_argument('--all', action='store_true', help='Show LEAN rows too')
a = p.parse_args()

import app  # same engine as the dashboard
q = {'bankroll': a.bankroll, 'kelly': a.kelly, 'model_weight': a.model_weight, 'prop_model_weight': a.prop_model_weight,
     'min_ev': a.min_ev, 'max_bet': a.max_bet, 'books': a.books, 'use_model': '0' if a.no_model else '1',
     'props': '0' if a.no_props else '1'}
res = app.app.test_client().get('/api/betting-board?' + urlencode(q)).get_json()
if not res.get('ok'):
    raise SystemExit(res.get('message'))
d = res['data']
if d['status'] != 'CACHED':
    raise SystemExit(d.get('message') or 'No cached game odds. Run python3 backend/update_odds.py first.')
print(f"Odds pulled {d['odds_fetched_at']} | {d['games']} games | {d['model_note']}"
      + (f" | {d['prop_note']}" if d.get('prop_note') else ''))
print('Books in cache:', ', '.join(f"{b['book']}{'*' if b['sharp'] else ''}" for b in d['books']), '(* = sharp/exchange)')
if d['missing_sharp']:
    print('Sharp books missing from this pull:', ', '.join(d['missing_sharp']))
if d.get('game_script'):
    print('\nGame script (expected margin -> pass / run volume):')
    for g in d['game_script']:
        print(f"  {g['team']:<4} vs {str(g['opponent'])[:22]:<22} {g['expected_margin']:+5.1f}  pass x{g['pass_mult']:.2f}  run x{g['rush_mult']:.2f}  {g['label']}")
rows = [b for b in d['bets'] if a.all or b['verdict'] == 'BET']
if not rows:
    print('\nNo bets clear the bar right now. PASS.')
for b in rows:
    stake = f"stake ${b['stake']:.0f} ({b['stake_pct']:.1%})" if b['verdict'] == 'BET' else 'no bet (small edge)'
    print(f"\nGrade {b.get('grade', '?')}/5  {b['verdict']:<4} {b['bet']:<40} {b['price']:+.0f} @ {b['book']:<12} {stake} "
          f" EV {b['ev']:+.1%}  fair {b['market_fair_odds']:+d}  x{b['multiplier']:.2f}   {b['game']}")
    for w in b['why']:
        print('       -', w)
print(f"\nTotal staked on BET rows: ${d['total_stake']:.0f}")
