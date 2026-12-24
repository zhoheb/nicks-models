"""V6.2 edge rules (from "The Quantitative Edge in Sports Pricing" + our own graded picks). Patches files in place.

  python3 backend/install_v6_2.py          install (backup goes to backup_before_v6_2/)
  python3 backend/install_v6_2.py --undo   put the backed-up files back
  python3 backend/install_v6_2.py --check  say whether V6.2 is installed

Needs V6.1 installed first. What it changes (Betting Board with profit rules only; other tabs unchanged):
  backend/market_engine.py
    1. A game line is only a BET if it is +EV against EVERY sharp book we have (at least 2).
       "Judge against the sharpest quote; a generous payout is an edge only if the reference is trustworthy."
       Our record: game lines +EV vs every sharp book 20-8 (+10.6u); +EV vs only some or only 1 sharp book -14.2u.
    2. A game line showing more than 10% edge is a LEAN with a "check this line" note (stale or bad price).
       "A large disagreement with the consensus is a reason to recheck, not to size up." Ours: EV>10% game lines lost.
    3. Max 2.5% of bankroll staked on any one game (all its picks together, best picks keep their stake first).
       "Positions on the same event are correlated, so size them as one exposure."
  backend/predictor.py
    4. Upcoming outdoor games use the kickoff forecast (wind, temperature) in the game model instead of a blank.
"""
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKUP = ROOT / 'backup_before_v6_2'
MARK = ROOT / 'data' / 'v6_2_installed.txt'
NEEDS = ROOT / 'data' / 'v6_1_installed.txt'
FILES = ['backend/market_engine.py', 'backend/predictor.py']

CAP_FN = '''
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


def board('''

PATCHES = {
    'backend/market_engine.py': [
        # 1. new profit-rule settings
        ("                'prop_focus': ('receiving_yards', 'receptions', 'rushing_yards', 'rushing_attempts')}\n",
         "                'prop_focus': ('receiving_yards', 'receptions', 'rushing_yards', 'rushing_attempts'),\n"
         "                # V6.2 (2026-12-24): game lines must be +EV against every sharp book (2+), game-line edges over 10%\n"
         "                # are treated as bad/stale prices, and one game can hold at most 2.5% of bankroll across all its picks.\n"
         "                'need_all_sharp': True, 'min_sharp_books': 2, 'max_game_ev': .10, 'game_cap_pct': .025}\n"),
        # 2. pass them into the board settings
        ("                  'prop_focus': r.get('prop_focus')})\n",
         "                  'prop_focus': r.get('prop_focus'), 'need_all_sharp': r.get('need_all_sharp', False),\n"
         "                  'min_sharp_books': r.get('min_sharp_books', 0), 'max_game_ev': r.get('max_game_ev'),\n"
         "                  'game_cap_pct': r.get('game_cap_pct')})\n"),
        # 3. game-line BET checks
        ("            verdict = 'BET' if ev >= s['min_ev'] and cons['sharp'] and stake_pct > 0 else 'LEAN'\n",
         "            verdict = 'BET' if ev >= s['min_ev'] and cons['sharp'] and stake_pct > 0 else 'LEAN'\n"
         "            if verdict == 'BET' and s.get('need_all_sharp') and not (len(others) >= s.get('min_sharp_books', 2) and beats == len(others)):\n"
         "                verdict = 'LEAN'  # V6.2\n"
         "                why.append(f'V6.2: needs +EV against every sharp book (at least {s.get(\"min_sharp_books\", 2)}); this beats {beats} of {len(others)}')\n"
         "            if verdict == 'BET' and s.get('max_game_ev') and ev > s['max_game_ev']:\n"
         "                verdict = 'LEAN'  # V6.2\n"
         "                why.append(f'V6.2: a {ev:.0%} edge on a game line is too big to trust (stale or bad price?). Check the line first')\n"),
        # 4. per-game exposure cap
        ("\ndef board(", CAP_FN),
        ("    bets = sorted(bets, key=lambda b: (-b['grade'], -b['grade_score'], -b['ev']))\n",
         "    bets = sorted(bets, key=lambda b: (-b['grade'], -b['grade_score'], -b['ev']))\n"
         "    if profit_rules and s.get('game_cap_pct'):\n"
         "        _cap_game_exposure(bets, s)  # V6.2\n"),
        ("                              '1/8 Kelly, max 1.5% per bet') if profit_rules else None,\n",
         "                              '1/8 Kelly, max 1.5% per bet. V6.2: game lines must beat every sharp book (2+) with an edge '\n"
         "                              'under 10%; max 2.5% of bankroll on any one game') if profit_rules else None,\n"),
    ],
    'backend/predictor.py': [
        ("def _row_for_game(r, tg, feats):\n",
         "_WX = {}\n"
         "def _forecast(r):\n"
         "    \"\"\"V6.2: kickoff forecast for an upcoming outdoor game ({'wind_mph','temp_f'}), {} for domes or if unavailable.\"\"\"\n"
         "    gid = r.get('game_id')\n"
         "    if r.get('home_score') is not None or not gid:\n"
         "        return {}\n"
         "    if gid not in _WX:\n"
         "        try:\n"
         "            import prop_role\n"
         "            wx = prop_role.weather(r.get('home_team'), LIVE_SEASON) or {}\n"
         "            same = (wx.get('game') or {}).get('game_id') == gid\n"
         "            _WX[gid] = wx if (same and wx.get('outdoor')) else {}\n"
         "        except Exception:\n"
         "            _WX[gid] = {}\n"
         "    return _WX[gid]\n"
         "\n"
         "def _row_for_game(r, tg, feats):\n"),
        ("            v=r.get(\"wind\"); row.append(np.nan if v is None else float(v)); missing += [f] if v is None else []\n",
         "            v=r.get(\"wind\")\n"
         "            if v is None: v=_forecast(r).get(\"wind_mph\")  # V6.2 forecast\n"
         "            row.append(np.nan if v is None else float(v)); missing += [f] if v is None else []\n"),
        ("            v=r.get(\"temp\"); row.append(np.nan if v is None else float(v)); missing += [f] if v is None else []\n",
         "            v=r.get(\"temp\")\n"
         "            if v is None: v=_forecast(r).get(\"temp_f\")  # V6.2 forecast\n"
         "            row.append(np.nan if v is None else float(v)); missing += [f] if v is None else []\n"),
    ],
}


def check():
    return MARK.exists()


def undo():
    if not BACKUP.exists():
        print('No backup_before_v6_2 folder, nothing to undo.')
        return
    for f in FILES:
        src = BACKUP / f
        if src.exists():
            shutil.copy2(src, ROOT / f)
    MARK.unlink(missing_ok=True)
    print('V6.2 removed: market_engine.py and predictor.py are back to how they were. Restart the dashboard.')


def install():
    if check():
        print('V6.2 is already installed.')
        return
    if not NEEDS.exists():
        sys.exit('V6.1 is not installed on this copy, so V6.2 stopped without changing anything.')
    texts = {f: (ROOT / f).read_text() for f in FILES}
    for f, pats in PATCHES.items():
        t = texts[f]
        for old, new in pats:
            if t.count(old) != 1:
                sys.exit(f'{f} does not look like expected (found {t.count(old)}x: {old.strip()[:60]!r}). Nothing changed.')
            t = t.replace(old, new)
        compile(t, f, 'exec')
        texts[f] = t
    BACKUP.mkdir(exist_ok=True)
    for f in FILES:
        (BACKUP / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / f, BACKUP / f)
    for f, t in texts.items():
        (ROOT / f).write_text(t)
    MARK.write_text(f'V6.2 installed {datetime.now(timezone.utc).isoformat()}\n')
    print('V6.2 installed. Restart the dashboard to use it. Undo: python3 backend/install_v6_2.py --undo')


if __name__ == '__main__':
    if '--undo' in sys.argv:
        undo()
    elif '--check' in sys.argv:
        print('V6.2 installed' if check() else 'V6.2 not installed')
    else:
        install()
