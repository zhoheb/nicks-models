"""View-only copy of the whole dashboard. Run on the Mac with the dashboard running:
    cd ~/Downloads/nfl_edge_model_v4_8_fixed && python3 backend/snapshot_export.py
Saves every screen's data from http://127.0.0.1:8765 into data/snapshot/ together with the page files.
Uses no Odds API credits (the dashboard only reads odds already downloaded).
The Odds API key is never written: any trace of it is replaced with HIDDEN before saving.
"""
import json
import os
import re
import shutil
import urllib.request
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data', 'snapshot')
API = 'http://127.0.0.1:8765'
ENDPOINTS = ['health', 'adjusted-predictions', 'prop-market-scan', 'odds', 'data-status', 'tonight-props',
             'manual-props', 'all-player-predictions', 'games-board', 'receipts', 'underdog-lab', 'matchup-fit',
             'betting-board', 'board-picks', 'first-quarter', 'player-unders', 'law-of-touchdowns',
             'receiver-matchups', 'prop-filters', 'parlay-legs']

ALL_WEEKS = {'betting-board', 'player-unders', 'first-quarter', 'parlay-legs'}


def secret():
    try:
        for line in open(os.path.join(ROOT, 'backend', '.env')):
            if line.strip().startswith('ODDS_API_KEY'):
                return line.split('=', 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ''


def scrub(text, key):
    if key and len(key) > 6:
        text = text.replace(key, 'HIDDEN')
    return re.sub(r'(apiKey=)[^&"\s]+', r'\1HIDDEN', text)


def main():
    key = secret()
    import time
    for _ in range(40):  # wait up to ~2 minutes for a freshly started dashboard
        try:
            urllib.request.urlopen(API + '/api/health', timeout=10)
            break
        except Exception:
            time.sleep(3)
    else:
        print('The dashboard is not running. Start it first, then run this again.')
        return
    os.makedirs(os.path.join(OUT, 'api'), exist_ok=True)
    ok = 0
    for e in ENDPOINTS:
        try:
            q = '?all_weeks=1' if e in ALL_WEEKS else ''  # shared copy shows the coming week too
            with urllib.request.urlopen(f'{API}/api/{e}{q}', timeout=600) as r:
                body = r.read().decode('utf-8')
        except urllib.error.HTTPError as err:
            body = err.read().decode('utf-8', 'replace')
        except Exception as err:
            body = json.dumps({'ok': False, 'message': f'Not available in this copy ({type(err).__name__})', 'data': {}})
        with open(os.path.join(OUT, 'api', e + '.json'), 'w') as f:
            f.write(scrub(body, key))
        ok += 1
        print(f'  saved {e}')
    html = open(os.path.join(ROOT, 'index.html')).read()
    files = re.findall(r'(?:src|href)="([\w.-]+\.(?:js|css))"', html)
    for name in files:
        shutil.copy(os.path.join(ROOT, name), os.path.join(OUT, name))
    stamp = datetime.now(timezone.utc).isoformat()
    with open(os.path.join(OUT, 'snapshot.json'), 'w') as f:
        json.dump({'saved_at': stamp, 'files': files, 'endpoints': ENDPOINTS}, f)
    shutil.copy(os.path.join(ROOT, 'index.html'), os.path.join(OUT, 'index_original.html'))
    print(f'Done: {ok} screens saved. Now tell Claude: "snapshot saved".')


if __name__ == '__main__':
    main()
