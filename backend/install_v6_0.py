"""V6.0 Betting Board profit rules. Patches the files in place (small, exact edits), keeps a backup.

  python3 backend/install_v6_0.py          install (backup goes to backup_before_v6_0/)
  python3 backend/install_v6_0.py --undo   put the backed-up files back
  python3 backend/install_v6_0.py --check  say whether V6.0 is installed

What V6.0 changes (Betting Board only; Player Unders and 1st Quarter tabs are untouched):
  1. Win chance = sharp market only. The football model / projections no longer add edge
     (they were ~13 points too optimistic on 654 graded picks). Props still need a projection,
     so the V5.9 skips still apply.
  2. A BET needs a price that beats the sharp fair line by 2%+ on its own.
  3. No player-prop Overs.
  4. Props where game script works against the bet are skipped.
  5. Sizing: 1/8 Kelly, max 1.5% of bankroll per bet, confidence multipliers capped at x1.5,
     no x0.75 penalty when the model disagrees.
  6. Grades no longer give points for model agreement.
Turn it off for one look: add &profit_rules=0 to /api/betting-board.
"""
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKUP = ROOT / 'backup_before_v6_0'
MARK = ROOT / 'data' / 'v6_0_installed.txt'
FILES = ['backend/market_engine.py', 'backend/app.py', 'betting_board.js']
TAG = 'V6.0 profit rules'

PATCHES = {
    'backend/market_engine.py': [
        # settings for the profit rules
        ("BOARD_MIN_PRICE, BOARD_MAX_PRICE = -200, 250          # Betting Board only shows odds from -200 to +250 (V5.8)\n",
         "BOARD_MIN_PRICE, BOARD_MAX_PRICE = -200, 250          # Betting Board only shows odds from -200 to +250 (V5.8)\n"
         "# V6.0 profit rules (Betting Board only). Graded picks 11/15-11/30 showed: the model/projection blend was ~13 pts\n"
         "# too optimistic, picks whose only edge came from the model lost, prop Overs lost, props against game script lost.\n"
         "PROFIT_RULES = {'model_weight': 0.0, 'prop_model_weight': 0.0, 'kelly_fraction': .125, 'max_bet_pct': .015,\n"
         "                'max_mult': 1.5, 'no_prop_overs': True, 'skip_script_against': True}\n"),
        # game lines: no x0.75 penalty for model disagreement under the rules
        ("                    mult *= .75\n                    why.append(f'Football model disagrees ×0.75 (",
         "                    mult *= 1.0 if s.get('profit_rules') else .75\n                    why.append(f'Football model disagrees{\"\" if s.get(\"profit_rules\") else \" ×0.75\"} ("),
        # props: no prop Overs
        ("            if side == 'Over' and tier in ('ELITE', 'STINGY'):\n                continue  # V5.9: never bet an over into a stingy defense\n",
         "            if side == 'Over' and tier in ('ELITE', 'STINGY'):\n                continue  # V5.9: never bet an over into a stingy defense\n"
         "            if side == 'Over' and s.get('no_prop_overs'):\n                continue  # V6.0: prop Overs lost money\n"),
        # props: no x0.75 penalty for projection disagreement under the rules
        ("                        mult *= .75\n                        why.append(f'Projection weaker than market ×0.75: ",
         "                        mult *= 1.0 if s.get('profit_rules') else .75\n                        why.append(f'Projection weaker than market{\"\" if s.get(\"profit_rules\") else \" ×0.75\"}: "),
        # props: skip when game script works against
        ("                    elif hurts:\n                        mult *= .8\n",
         "                    elif hurts:\n                        if s.get('skip_script_against'):\n                            continue  # V6.0: props against game script lost\n                        mult *= .8\n"),
        # grades: model agreement no longer counts
        ("    if 'agrees' in why or 'backs it' in why:\n        model_pts, disagrees = 10, False\n",
         "    if b.get('profit_rules'):\n        model_pts, disagrees = 5, False   # V6.0: model agreement didn't predict wins\n"
         "    elif 'agrees' in why or 'backs it' in why:\n        model_pts, disagrees = 10, False\n"),
        # board(): new switch
        ("          game_markets=True, tier_size=None, min_price=None, max_price=None):\n",
         "          game_markets=True, tier_size=None, min_price=None, max_price=None, profit_rules=False):\n"),
        ("    if not payload.get('ok'):\n        return {'status': payload.get('status', 'NOT_FETCHED'),",
         "    if profit_rules:\n"
         "        r = PROFIT_RULES\n"
         "        s.update({'model_weight': r['model_weight'], 'prop_model_weight': r['prop_model_weight'],\n"
         "                  'kelly_fraction': min(s['kelly_fraction'], r['kelly_fraction']),\n"
         "                  'max_bet_pct': min(s['max_bet_pct'], r['max_bet_pct']), 'max_mult': min(s['max_mult'], r['max_mult']),\n"
         "                  'no_prop_overs': r['no_prop_overs'], 'skip_script_against': r['skip_script_against'], 'profit_rules': True})\n"
         "    if not payload.get('ok'):\n        return {'status': payload.get('status', 'NOT_FETCHED'),"),
        ("    for b in best.values():\n        b['grade'], b['grade_score'] = grade(b)\n",
         "    for b in best.values():\n        if profit_rules:\n            b['profit_rules'] = True\n        b['grade'], b['grade_score'] = grade(b)\n"),
        ("        'settings': {**s, 'my_books': sorted(s['my_books'])},\n    }\n",
         "        'settings': {**s, 'my_books': sorted(s['my_books'])},\n"
         "        'profit_rules': bool(profit_rules),\n"
         "        'profit_rules_note': ('V6.0 profit rules on: sharp-market odds only, 2%+ edge, no prop Overs, '\n"
         "                              'no props against game script, 1/8 Kelly, max 1.5% per bet') if profit_rules else None,\n"
         "    }\n"),
    ],
    'backend/app.py': [
        ('model_weight=_num("model_weight",.15),min_ev=_num("min_ev",.02),max_bet_pct=_num("max_bet",.03),my_books=_books(),',
         'model_weight=_num("model_weight",.15),min_ev=_num("min_ev",.02),max_bet_pct=_num("max_bet",.03),my_books=_books(),'
         'profit_rules=a.get("profit_rules","1")!="0",'),
    ],
    'betting_board.js': [
        ("   const bets=d.bets||[],n=bets.filter(b=>b.verdict==='BET').length;",
         "   if(d.profit_rules&&d.settings){s.kelly=d.settings.kelly_fraction;s.max_bet=d.settings.max_bet_pct;status.innerHTML+=` · <b>${esc(d.profit_rules_note||'')}</b>`}\n"
         "   const bets=d.bets||[],n=bets.filter(b=>b.verdict==='BET').length;"),
    ],
}


def installed():
    return MARK.exists()


def install():
    if installed():
        print('V6.0 is already installed. Nothing changed.')
        return
    texts = {}
    for rel, edits in PATCHES.items():
        t = (ROOT / rel).read_text(encoding='utf-8')
        for old, new in edits:
            n = t.count(old)
            if n != 1:
                print(f'STOPPED: {rel} is not the version this update expects (found a spot {n} times, needed 1).')
                print('Nothing was changed. Send this message to Claude.')
                print('   missing text starts with:', old.strip().splitlines()[0][:80])
                sys.exit(1)
            t = t.replace(old, new)
        texts[rel] = t
    BACKUP.mkdir(exist_ok=True)
    for rel in FILES:
        dest = BACKUP / rel.replace('/', '__')
        if not dest.exists():
            shutil.copy2(ROOT / rel, dest)
    for rel, t in texts.items():
        (ROOT / rel).write_text(t, encoding='utf-8')
    MARK.write_text(datetime.now(timezone.utc).isoformat(), encoding='utf-8')
    print('V6.0 profit rules installed. Backup in backup_before_v6_0/.')
    print('Now restart the app (Control-C in the app window, then: python3 backend/app.py).')


def undo():
    if not BACKUP.exists():
        print('No backup_before_v6_0 folder, so there is nothing to undo.')
        return
    for rel in FILES:
        src = BACKUP / rel.replace('/', '__')
        if src.exists():
            shutil.copy2(src, ROOT / rel)
    if MARK.exists():
        MARK.unlink()
    print('Undone: the files from before V6.0 are back. Restart the app.')


if __name__ == '__main__':
    arg = sys.argv[1] if len(sys.argv) > 1 else ''
    if arg == '--undo':
        undo()
    elif arg == '--check':
        print('V6.0 installed since ' + MARK.read_text().strip() if installed() else 'V6.0 is not installed.')
    else:
        install()
