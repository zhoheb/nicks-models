"""V6.1 player props: starters only + trained model + simulated odds. Patches files in place, keeps a backup.

  python3 backend/install_v6_1.py          install (backup goes to backup_before_v6_1/)
  python3 backend/install_v6_1.py --undo   put the backed-up files back
  python3 backend/install_v6_1.py --check  say whether V6.1 is installed

Needs V6.0 (profit rules) installed first. New files that come with it (in the zip):
  backend/prop_role.py         starter / fill-in check, normal-role games, pace, pressure, weather
  backend/prop_sim.py          trained model per market + 10,000-run simulation
  backend/train_prop_models.py trains the model and prints the 2026 backtest
  backend/prop_report.py       record of V6.1 picks (by role, market, CLV) once they are graded
What this script changes:
  backend/prop_model.py     starter filter, normal-role games, trained model blend, weather, simulated odds
  backend/market_engine.py  props: model must agree, 3%+ edge, focus markets, role saved with each pick
  backend/pick_tracker.py   saves projection / role / snap share / sharp books with every pick (extra_json)
  backend/app.py            version label
"""
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKUP = ROOT / 'backup_before_v6_1'
MARK = ROOT / 'data' / 'v6_1_installed.txt'
NEEDS = ROOT / 'data' / 'v6_0_installed.txt'
FILES = ['backend/prop_model.py', 'backend/market_engine.py', 'backend/pick_tracker.py', 'backend/app.py']

PATCHES = {
    'backend/prop_model.py': [
        # load the role context + trained-model projections once per call
        ("    except Exception:sit_ctx={\"starters\":{},\"this_week\":{},\"unsettled\":{},\"last_week\":{},\"rows_by_team_week\":{}}\n",
         "    except Exception:sit_ctx={\"starters\":{},\"this_week\":{},\"unsettled\":{},\"last_week\":{},\"rows_by_team_week\":{}}\n"
         "    # V6.1: starter/role filter (snap counts) + trained model projections for every starter's next game\n"
         "    try:\n"
         "        import prop_role\n"
         "        role_ctx=prop_role.context(df,LIVE_SEASON)\n"
         "    except Exception:\n"
         "        role_ctx=None\n"
         "    try:\n"
         "        import prop_sim\n"
         "        sim_proj=prop_sim.upcoming(LIVE_SEASON); sim_rep=(prop_sim.load() or {}).get(\"report\",{})\n"
         "    except Exception:\n"
         "        sim_proj,sim_rep={},{}\n"),
        ("        sit_cache={}\n",
         "        sit_cache={}\n        role_cache={}\n"),
        # starter check right after the V5.9 situation check, then rebuild the baseline from normal-role games
        ("                skipped.append({\"player\":name,\"team\":team,\"opponent\":opponent,\"position\":pos,\"market\":market,\"reason\":sit_cache[kind]})\n"
         "                continue\n",
         "                skipped.append({\"player\":name,\"team\":team,\"opponent\":opponent,\"position\":pos,\"market\":market,\"reason\":sit_cache[kind]})\n"
         "                continue\n"
         "            # V6.1: starters only (snap share), no backups / part-timers / short-term injury fill-ins\n"
         "            role=None; hist_role=hist\n"
         "            if role_ctx is not None:\n"
         "                if kind not in role_cache:\n"
         "                    try:role_cache[kind]=prop_role.check(name,team,pos,market,hist,LIVE_SEASON,role_ctx)\n"
         "                    except Exception:role_cache[kind]=None\n"
         "                role=role_cache[kind]\n"
         "                if role and not role[\"ok\"]:\n"
         "                    skipped.append({\"player\":name,\"team\":team,\"opponent\":opponent,\"position\":pos,\"market\":market,\"reason\":role[\"reason\"]})\n"
         "                    continue\n"
         "                # only games where he played his normal role (no early exits, no pre-promotion games)\n"
         "                if role and role.get(\"normal_weeks\"):\n"
         "                    hist_role=hist.filter((pl.col(\"season\")<LIVE_SEASON)|pl.col(\"week\").is_in(list(role[\"normal_weeks\"])))\n"
         "                    v2=_vals(hist_role,c)\n"
         "                    if v2:\n"
         "                        vals=v2; baseline=_blend(vals)\n"),
        ("            quality_projection,quality_meta=player_quality.estimate(hist,market,LIVE_SEASON,baseline)\n",
         "            quality_projection,quality_meta=player_quality.estimate(hist_role,market,LIVE_SEASON,baseline)\n"),
        # blend with the trained model, weather, simulated distribution
        ("            sd=max(meta[\"sd_floor\"],_sd(vals) or meta[\"sd_floor\"])\n",
         "            sd=max(meta[\"sd_floor\"],_sd(vals) or meta[\"sd_floor\"])\n"
         "            # V6.1: trained model (pace, pressure, role shares, spread/total, rest) blended by its backtest,\n"
         "            # forecast weather, then 10,000 simulated games -> chance of clearing any line\n"
         "            extra={\"role\":None,\"sim_q\":None,\"model_projection\":None,\"model_weight\":0.0}\n"
         "            if role_ctx is not None:\n"
         "                try:\n"
         "                    envm=prop_role.env_multiplier(team,opponent,market,pos,df,LIVE_SEASON)\n"
         "                    ml=sim_proj.get((_norm_name(name),team,market))\n"
         "                    w=(sim_rep.get(market) or {}).get(\"blend\",0.0) if ml is not None else 0.0\n"
         "                    old=projection*envm[\"matchup\"]\n"
         "                    projection=max(0.0,((w*ml if ml is not None else 0.0)+(1-w)*old)*envm[\"weather\"])\n"
         "                    q=prop_sim.quantiles(market,projection) if market in prop_sim.MARKETS else None\n"
         "                    if q:sd=max(meta[\"sd_floor\"]*.5,(q[84]-q[16])/2)\n"
         "                    extra={\"role\":(role or {}).get(\"role\"),\"snap_share_l3\":(role or {}).get(\"snap_l3\"),\n"
         "                           \"carry_share_l3\":(role or {}).get(\"carry_share_l3\"),\"sim_q\":q,\n"
         "                           \"model_projection\":None if ml is None else round(ml,1),\"model_weight\":w,\n"
         "                           \"old_projection\":round(old,1),\"env_notes\":envm[\"notes\"],\"weather\":envm[\"wx\"]}\n"
         "                except Exception as e:\n"
         "                    extra={\"role\":(role or {}).get(\"role\"),\"sim_q\":None,\"model_error\":str(e)[:120]}\n"),
        ("            if len(vals)>=5:evidence.append(f\"{len(vals)} recent games in baseline\")\n",
         "            if len(vals)>=5:evidence.append(f\"{len(vals)} recent games in baseline\")\n"
         "            for n_ in reversed(extra.get(\"env_notes\") or []):evidence.insert(0,n_)\n"
         "            if extra.get(\"model_projection\") is not None:\n"
         "                evidence.insert(0,f\"Trained model {extra['model_projection']:.1f}, old projection {extra['old_projection']:.1f} ({extra['model_weight']:.0%} model)\")\n"
         "            if extra.get(\"snap_share_l3\") is not None:\n"
         "                evidence.insert(0,f\"{extra['role']}: {extra['snap_share_l3']:.0%} of snaps last 3 games\"+\n"
         "                                (f\", {extra['carry_share_l3']:.0%} of RB carries\" if extra.get('carry_share_l3') is not None else \"\"))\n"),
        ('"status":"OPPORTUNITY_PRIOR_SHRUNK"})', '"status":"OPPORTUNITY_PRIOR_SHRUNK",**extra})'),
        ('"status":"WAITING_MARKET_LINE"})', '"status":"WAITING_MARKET_LINE",**extra})'),
        ("                over_prob=player_quality.probability_over(market,r[\"line\"],projection,sd)\n",
         "                over_prob=prop_sim.prob_over(extra[\"sim_q\"],r[\"line\"]) if extra.get(\"sim_q\") else player_quality.probability_over(market,r[\"line\"],projection,sd)\n"),
    ],
    'backend/market_engine.py': [
        ("                'max_mult': 1.5, 'no_prop_overs': True, 'skip_script_against': True}\n",
         "                'max_mult': 1.5, 'no_prop_overs': True, 'skip_script_against': True,\n"
         "                # V6.1 (Zach 2026-12-09): props need 3%+ edge, the simulated model must agree with the side,\n"
         "                # and only the markets where the new model beat the old one in the 2026 backtest are bet.\n"
         "                'prop_min_ev': .03, 'require_model_agrees': True,\n"
         "                'prop_focus': ('receiving_yards', 'receptions', 'rushing_yards', 'rushing_attempts')}\n"),
        ("                  'no_prop_overs': r['no_prop_overs'], 'skip_script_against': r['skip_script_against'], 'profit_rules': True})\n",
         "                  'no_prop_overs': r['no_prop_overs'], 'skip_script_against': r['skip_script_against'], 'profit_rules': True,\n"
         "                  'prop_min_ev': r.get('prop_min_ev', 0), 'require_model_agrees': r.get('require_model_agrees', False),\n"
         "                  'prop_focus': r.get('prop_focus')})\n"),
        ("        p_mod_over = _over_prob(mk, line, proj['projection'], sd) if proj and proj.get('projection') is not None else None\n",
         "        p_mod_over = _over_prob(mk, line, proj['projection'], sd) if proj and proj.get('projection') is not None else None\n"
         "        if proj.get('sim_q'):\n"
         "            try:\n"
         "                import prop_sim\n"
         "                p_mod_over = prop_sim.prob_over(proj['sim_q'], line)  # V6.1: 10,000 simulated games\n"
         "            except Exception:\n"
         "                pass\n"
         "        if s.get('prop_focus') and mk not in s['prop_focus']:\n"
         "            continue  # V6.1: focus markets only on the Betting Board\n"),
        ("            p_mod = None if p_mod_over is None else (p_mod_over if side_i == 0 else 1 - p_mod_over)\n",
         "            p_mod = None if p_mod_over is None else (p_mod_over if side_i == 0 else 1 - p_mod_over)\n"
         "            if s.get('require_model_agrees') and (p_mod is None or p_mod < p_mkt):\n"
         "                continue  # V6.1: the simulated model has to like this side at least as much as the sharp market\n"),
        ("                verdict = ('BET' if ev >= s['min_ev'] and stake_pct > 0 and (mm['sharp'] or p_mod is not None)\n",
         "                verdict = ('BET' if ev >= max(s['min_ev'], s.get('prop_min_ev', 0)) and stake_pct > 0 and (mm['sharp'] or p_mod is not None)\n"),
        ("                    'defense_tier': tier, 'defense_note': proj.get('defense_note'),\n",
         "                    'defense_tier': tier, 'defense_note': proj.get('defense_note'),\n"
         "                    'role': proj.get('role'), 'snap_share': proj.get('snap_share_l3'), 'model_version': 'V6.1',\n"
         "                    'model_projection': proj.get('model_projection'), 'old_projection': proj.get('old_projection'),\n"),
        ("        'profit_rules_note': ('V6.0 profit rules on: sharp-market odds only, 2%+ edge, no prop Overs, '\n"
         "                              'no props against game script, 1/8 Kelly, max 1.5% per bet') if profit_rules else None,\n",
         "        'profit_rules_note': ('V6.1 rules on: sharp-market odds only, 2%+ edge (props 3%+, starters only, model must agree, '\n"
         "                              'rec yds/receptions/rush yds/rush att only), no prop Overs, no props against game script, '\n"
         "                              '1/8 Kelly, max 1.5% per bet') if profit_rules else None,\n"),
    ],
    'backend/pick_tracker.py': [
        ("          status TEXT DEFAULT 'OPEN', graded_at TEXT, grade_note TEXT);\n        \"\"\")\n",
         "          status TEXT DEFAULT 'OPEN', graded_at TEXT, grade_note TEXT);\n        \"\"\")\n"
         "        try:  # V6.1: everything the board knew when the pick was saved\n"
         "            c.execute(\"ALTER TABLE board_picks ADD COLUMN extra_json TEXT\")\n"
         "        except Exception:\n"
         "            pass\n"),
        ("            new += cur.rowcount\n",
         "            new += cur.rowcount\n"
         "            if cur.rowcount:\n"
         "                c.execute(\"UPDATE board_picks SET extra_json=? WHERE pick_key=?\", (json.dumps({\n"
         "                    k: b.get(k) for k in ('projection', 'model_prob', 'true_prob', 'market_fair_prob', 'model_version',\n"
         "                                          'role', 'snap_share', 'model_projection', 'old_projection', 'defense_tier',\n"
         "                                          'game_script', 'reference_book', 'reference_line', 'sharp_books', 'stake',\n"
         "                                          'multiplier', 'last_update')}, default=str), _key(b)))\n"),
    ],
    'backend/app.py': [
        ('{"ok":True,"version":"5.9-prop-defense-filters"', '{"ok":True,"version":"6.1-prop-starters-sim"'),
    ],
}


def installed():
    return MARK.exists()


def install():
    if installed():
        print('V6.1 is already installed. Nothing changed.')
        return
    if not NEEDS.exists():
        print('STOPPED: V6.0 (profit rules) has to be installed first: python3 backend/install_v6_0.py')
        sys.exit(1)
    for f in ('prop_role.py', 'prop_sim.py', 'train_prop_models.py', 'prop_report.py'):
        if not (ROOT / 'backend' / f).exists():
            print(f'STOPPED: backend/{f} is missing. Unzip prop_starters_update_v6_1.zip into the model folder first.')
            sys.exit(1)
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
    print('V6.1 installed. Backup in backup_before_v6_1/.')


def undo():
    if not BACKUP.exists():
        print('No backup_before_v6_1 folder, so there is nothing to undo.')
        return
    for rel in FILES:
        src = BACKUP / rel.replace('/', '__')
        if src.exists():
            shutil.copy2(src, ROOT / rel)
    if MARK.exists():
        MARK.unlink()
    print('Undone: the files from before V6.1 are back (V6.0 rules stay on). Restart the app.')


if __name__ == '__main__':
    arg = sys.argv[1] if len(sys.argv) > 1 else ''
    if arg == '--undo':
        undo()
    elif arg == '--check':
        print('V6.1 installed since ' + MARK.read_text().strip() if installed() else 'V6.1 is not installed.')
    else:
        install()
