"""Betting Board report card: how the graded picks did before V6.0 and since V6.0.

  python3 backend/board_report.py

Reads data/nfl_edge.sqlite only (no Odds API credits). Also re-scores the old picks with
the V6.0 rules so you can compare like with like.
"""
import json
import math
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / 'data' / 'nfl_edge.sqlite'
MARK = ROOT / 'data' / 'v6_0_installed.txt'
GAME = ('h2h', 'spreads', 'totals')


def dec(o):
    return 1 + o / 100 if o > 0 else 1 + 100 / -o


def implied(o):
    return 1 / dec(o)


def passes_v6(p):
    """Would this old pick still be a BET under the V6.0 rules?"""
    if p['fair_prob'] is None:
        return False
    if p['market'] not in GAME and ' Over ' in (p['bet'] or ''):
        return False
    if 'Game script works against' in (p['why_json'] or ''):
        return False
    return p['fair_prob'] * dec(p['price']) - 1 >= .02


def line(name, rows):
    n = len(rows)
    if not n:
        return f'{name:<26}{0:>6}'
    w = sum(1 for r in rows if r['result'] == 'W')
    flat = sum(r['flat_profit'] or 0 for r in rows)
    kelly = sum(r['profit_units'] or 0 for r in rows)
    exp = sum(implied(r['price']) for r in rows)
    var = sum(implied(r['price']) * (1 - implied(r['price'])) for r in rows)
    z = (w - exp) / math.sqrt(var) if var else 0
    return (f'{name:<26}{n:>6}{w:>5}-{n - w:<5}{w / n:>7.1%}{flat:>+9.1f}{flat / n:>+8.1%}{kelly:>+9.2f}'
            f'{exp / n:>9.1%}{z:>+7.1f}')


def table(title, rows):
    print(f'\n{title}')
    print(f'{"":<26}{"picks":>6}{"record":>11}{"win%":>7}{"flat u":>9}{"ROI":>8}{"kelly u":>9}{"needed":>9}{"luck?":>7}')
    print(line('ALL', rows))
    for g in (5, 4, 3, 2, 1):
        print(line(f'  grade {g}', [r for r in rows if r['grade'] == g]))
    print(line('  game lines', [r for r in rows if r['market'] in GAME]))
    print(line('  props: Overs', [r for r in rows if r['market'] not in GAME and ' Over ' in (r['bet'] or '')]))
    print(line('  props: Unders', [r for r in rows if r['market'] not in GAME and ' Under ' in (r['bet'] or '')]))


def main():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    rows = [dict(r) for r in c.execute("SELECT * FROM board_picks WHERE result IN ('W','L') ORDER BY commence_time")]
    since = MARK.read_text().strip() if MARK.exists() else None
    old = [r for r in rows if not since or r['created_at'] < since]
    new = [r for r in rows if since and r['created_at'] >= since]
    print('BETTING BOARD REPORT CARD  (W/L only; pushes and voids left out)')
    print('"needed" = win % the odds required to break even. "luck?" = how many standard deviations')
    print('above (+) or below (-) that the record is. Anything between -2 and +2 can easily be luck.')
    table('BEFORE V6.0 (old rules)', old)
    table('OLD PICKS THAT WOULD STILL PASS THE V6.0 RULES', [r for r in old if passes_v6(r)])
    if since:
        table(f'SINCE V6.0 (installed {since[:10]})', new)
        if len(new) < 150:
            print(f'\nOnly {len(new)} graded picks since V6.0. Wait for about 150+ before judging it.')
    else:
        print('\nV6.0 is not installed yet.')


if __name__ == '__main__':
    main()
