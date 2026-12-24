"""Average Joe share export. Run on the Mac:
    cd ~/Downloads/nfl_edge_model_v4_8_fixed && python3 backend/share_export.py
1. Asks the running dashboard (http://127.0.0.1:8765) to grade finished picks and refresh the board
   (no Odds API credits: it only uses odds already downloaded).
2. Reads the saved Betting Board picks (the same ones the Receipts tab grades) for the coming NFL week.
3. Writes data/share/average_joe_picks.json. No API key or private settings go in that file.
"""
import json
import os
import sqlite3
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(ROOT, 'data', 'nfl_edge.sqlite')
OUT_DIR = os.path.join(ROOT, 'data', 'share')
OUT = os.path.join(OUT_DIR, 'average_joe_picks.json')
API = 'http://127.0.0.1:8765'
ET = ZoneInfo('America/New_York')
SHARE_START = '2026-12-15'   # first week posted publicly (NFL week 15); the public record counts from here
WEEK1_TUESDAY = '2026-09-08'


def week_key(ts):
    d = datetime.fromisoformat(str(ts).replace('Z', '+00:00')).astimezone(ET).date()
    return (d - timedelta(days=(d.weekday() - 1) % 7)).isoformat()


def week_number(key):
    return (datetime.fromisoformat(key) - datetime.fromisoformat(WEEK1_TUESDAY)).days // 7 + 1


def ping(path):
    try:
        with urllib.request.urlopen(API + path, timeout=180) as r:
            return r.status == 200
    except Exception:
        return False


def main():
    graded = ping('/api/board-picks')
    refreshed = ping('/api/betting-board?all_weeks=1')
    if not (graded and refreshed):
        print('Note: the dashboard is not running, so I used the picks already saved. '
              'To include the newest odds, start the dashboard and run this again.')
    c = sqlite3.connect(f'file:{DB}?mode=ro', uri=True)
    c.row_factory = sqlite3.Row
    rows = [dict(r) for r in c.execute('SELECT * FROM board_picks ORDER BY commence_time, grade DESC, id')]
    now = datetime.now(timezone.utc)
    upcoming = [r for r in rows if datetime.fromisoformat(r['commence_time'].replace('Z', '+00:00')) > now]
    weeks = sorted({week_key(r['commence_time']) for r in upcoming})
    this_week = weeks[0] if weeks else week_key(now.isoformat())
    if len(weeks) > 1 and now.astimezone(ET).weekday() == 0:  # Monday: post next week, keep tonight's game too
        this_week = weeks[1]

    def slim(r):
        return {k: r.get(k) for k in ('commence_time', 'game', 'home_team', 'away_team', 'market', 'selection',
                                       'line', 'player', 'bet', 'book', 'price', 'grade', 'ev', 'fair_prob',
                                       'units', 'result', 'flat_profit', 'profit_units', 'status')} | {'week': week_key(r['commence_time'])}

    picks = [slim(r) for r in rows if week_key(r['commence_time']) == this_week or
             (r in upcoming and week_key(r['commence_time']) < this_week)]
    record = [slim(r) for r in rows if week_key(r['commence_time']) >= SHARE_START and r['status'] == 'GRADED']
    os.makedirs(OUT_DIR, exist_ok=True)
    data = {'generated_at': now.isoformat(), 'week_key': this_week, 'week_number': week_number(this_week),
            'share_start': SHARE_START, 'dashboard_refreshed': graded and refreshed,
            'picks': picks, 'record_picks': record}
    with open(OUT, 'w') as f:
        json.dump(data, f, indent=1)
    print(f'Done. Week {week_number(this_week)}: {len(picks)} picks saved for the Average Joe page.')
    print('Now tell Claude: "picks exported".')


if __name__ == '__main__':
    main()
