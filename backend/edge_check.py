"""Is the Betting Board actually beating the market? (V6.2, from "The Quantitative Edge in Sports Pricing")

  python3 backend/edge_check.py                    every graded board pick
  python3 backend/edge_check.py --since 2026-12-24 only picks saved on/after that date (e.g. since V6.2)

What it prints for each group:
  record, flat units, ROI      what happened (noisy: a 20-pick hot streak means very little)
  beat the close               closing sharp fair price vs the price we got. Positive = the market moved our way.
                               This is the fastest honest sign of an edge; it shows up long before profit does.
  t                            how sure we can be the profit isn't luck (2.33+ = real at 95-99%)
  picks needed                 how many picks it takes to prove the edge we claim, at 95% one-sided
Then the V6.2 retro: old game-line picks that would still be BETs under the new rules vs the ones it drops.
"""
import json
import math
import re
import sqlite3
import sys
from pathlib import Path

DB = Path(__file__).resolve().parent.parent / 'data' / 'nfl_edge.sqlite'


def dec(p):
    p = float(p)
    return 1 + p / 100 if p > 0 else 1 + 100 / abs(p)


def sharp_check(r):
    w = ' '.join(json.loads(r['why_json'] or '[]'))
    m = re.search(r'\+EV against all (\d+) sharp', w)
    if m:
        return int(m.group(1)), int(m.group(1))
    m = re.search(r'\+EV against (\d+) of (\d+) sharp', w)
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def line(name, rs):
    if not rs:
        print(f'  {name:34s} no graded picks')
        return
    n = len(rs)
    w = sum(r['result'] == 'W' for r in rs)
    prof = [r['flat_profit'] or 0.0 for r in rs]
    tot = sum(prof)
    mean = tot / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in prof) / (n - 1)) if n > 1 else 0
    t = mean / (sd / math.sqrt(n)) if sd else 0
    need = sum(1 / dec(r['price']) for r in rs) / n
    claimed = sum(r['ev'] or 0 for r in rs) / n
    closes = [r['close_fair_prob'] - 1 / dec(r['price']) for r in rs if r['close_fair_prob'] is not None]
    clv = f'{sum(closes) / len(closes) * 100:+.1f} pts' if closes else '   n/a'
    picks_needed = f'{(2.33 * (sd or 1) / claimed) ** 2:,.0f}' if claimed > 0 else 'n/a'
    print(f'  {name:34s} {w}-{n - w}  {tot:+6.1f}u  ROI {mean:+6.1%}  won {w / n:5.1%} (needed {need:5.1%})  '
          f'beat the close {clv}  t {t:+.2f}  claimed edge {claimed:.1%} -> picks needed {picks_needed}')


def main():
    since = sys.argv[sys.argv.index('--since') + 1] if '--since' in sys.argv else '0000'
    con = sqlite3.connect(f'file:{DB}?mode=ro', uri=True)
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute(
        "select * from board_picks where result in ('W','L') and created_at >= ? order by created_at", (since,))]
    print(f'Graded Betting Board picks since {since if since != "0000" else "the start"}: {len(rows)}\n')
    games = [r for r in rows if not r['player']]
    props = [r for r in rows if r['player']]
    line('all picks', rows)
    line('game lines', games)
    line('player props', props)
    print('\nV6.2 retro on game lines (would the new rules have kept it?)')
    keep = [r for r in games if (lambda b, n: n >= 2 and b == n)(*sharp_check(r)) and (r['ev'] or 0) <= .10]
    drop = [r for r in games if r not in keep]
    line('kept: +EV vs every sharp, edge<=10%', keep)
    line('dropped by V6.2', drop)
    print('\nRead it like this: trust "beat the close" and t before the W-L. Under ~2 for t is still noise.')


if __name__ == '__main__':
    main()
