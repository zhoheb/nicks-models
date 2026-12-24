"""V6.1 report card for player-prop picks: record by role, market and grade, plus closing-line value.

  python3 backend/prop_report.py

Read-only. Uses the pick records the app already keeps (open the Receipts tab first so new results get graded).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pick_tracker  # noqa: E402
import store  # noqa: E402


def line(label, rows):
    w = sum(1 for r in rows if r['result'] == 'W')
    l = sum(1 for r in rows if r['result'] == 'L')
    units = sum(r['flat_profit'] or 0 for r in rows if r['result'] in ('W', 'L', 'P'))
    clv = [r['clv'] for r in rows if r['clv'] is not None]
    beat = f"{sum(1 for x in clv if x > 0) / len(clv):.0%}" if clv else '-'
    exp = [r['model_prob'] for r in rows if r['result'] in ('W', 'L')]
    exp = [x for x in exp if x is not None]
    print(f"  {label:34s} {w:3d}-{l:<3d} {(w / (w + l) if w + l else 0):6.1%}  flat {units:+6.1f}u  "
          f"beat close {beat:>4s}  model expected {(sum(exp) / len(exp) if exp else 0):.0%}")


if __name__ == '__main__':
    pick_tracker.init()
    with store.conn() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM board_picks WHERE extra_json LIKE '%V6.1%'")]
    if not rows:
        print('No V6.1 prop picks saved yet. They appear after the Betting Board shows V6.1 BETs.')
        sys.exit(0)
    done = [r for r in rows if r['result'] in ('W', 'L', 'P')]
    print(f'V6.1 prop picks: {len(rows)} saved, {len(done)} graded.\n')
    print('All'); line('all V6.1 props', done)
    for key, name in (('market', 'By market'), ('grade', 'By grade')):
        print(name)
        for v in sorted({r[key] for r in done}, key=str):
            line(str(v), [r for r in done if r[key] == v])
    print('By role')
    roles = {}
    for r in done:
        role = (json.loads(r['extra_json'] or '{}').get('role') or '?').split(' (')[0]
        roles.setdefault(role, []).append(r)
    for k, v in roles.items():
        line(k, v)
    print('\nJudge it after about 150 graded picks. Fewer than that is mostly luck either way.')
