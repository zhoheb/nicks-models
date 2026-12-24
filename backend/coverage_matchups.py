"""Optional, explicitly sourced receiver-vs-coverage diagnostics. No network/API calls.

Provide data/coverage_player_splits.csv and data/coverage_team_rates.csv.
These are not included in nflverse weekly player statistics. Missing coverage data
must never be interpreted as a favorable matchup.
"""
import csv
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'data'

def _read(name, required):
    path = DATA / name
    if not path.exists(): return [], f'Missing {name}'
    with path.open(newline='', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        if not required.issubset(set(reader.fieldnames or [])):
            return [], f'{name} needs columns: {", ".join(sorted(required))}'
        rows = list(reader)
    return rows, None

def _number(row, key):
    try: return float(row[key])
    except (KeyError, TypeError, ValueError): return None

def board():
    players, p_error = _read('coverage_player_splits.csv', {'player','team','season','coverage','routes','targets','yards','source'})
    defenses, d_error = _read('coverage_team_rates.csv', {'team','season','zone_rate','man_rate','coverage_snaps','source'})
    if p_error or d_error:
        return {'status':'MISSING_COVERAGE_DATA','notes':[x for x in (p_error,d_error) if x], 'matchups':[], 'odds_api_credits':0}
    by_player={}
    for p in players:
        if p['coverage'].strip().lower() not in ('zone','man'): continue
        key=(p['player'].strip(),p['team'].strip().upper(),p['season'].strip())
        by_player.setdefault(key,{})[p['coverage'].strip().lower()]=p
    result=[]
    for (name,team,season),split in by_player.items():
        if not all(k in split for k in ('zone','man')): continue
        z,m=split['zone'],split['man']
        zr,mr=_number(z,'routes'),_number(m,'routes')
        zt,mt=_number(z,'targets'),_number(m,'targets')
        zy,my=_number(z,'yards'),_number(m,'yards')
        if any(x is None or x<0 for x in (zr,mr,zt,mt,zy,my)) or zr<30 or mr<30: continue
        z_yprr,m_yprr=zy/zr,my/mr
        z_tprr,m_tprr=zt/zr,mt/mr
        for d in defenses:
            if d['season'].strip()!=season or d['team'].strip().upper()==team: continue
            zone,man,snaps=_number(d,'zone_rate'),_number(d,'man_rate'),_number(d,'coverage_snaps')
            if any(x is None for x in (zone,man,snaps)) or not 0<=zone<=1 or not 0<=man<=1 or zone+man<0.9 or zone+man>1.1 or snaps<100:continue
            # Pure descriptive matchup diagnostics, not a calibrated betting probability.
            weighted_yprr=zone*z_yprr+man*m_yprr
            weighted_tprr=zone*z_tprr+man*m_tprr
            result.append({'player':name,'team':team,'opponent':d['team'].strip().upper(),'season':season,
                'zone_yprr':round(z_yprr,3),'man_yprr':round(m_yprr,3),
                'zone_tprr':round(z_tprr,3),'man_tprr':round(m_tprr,3),
                'opponent_zone_rate':round(zone,3),'opponent_man_rate':round(man,3),
                'coverage_weighted_yprr':round(weighted_yprr,3),
                'coverage_weighted_tprr':round(weighted_tprr,3),
                'zone_yprr_advantage':round(z_yprr-m_yprr,3),
                'sample_routes':int(zr+mr),'defense_coverage_snaps':int(snaps),
                'player_source':z['source'],'defense_source':d['source'],
                'note':'Descriptive coverage matchup only; not a player projection, prop EV, or confirmation of expected coverage.'})
    result.sort(key=lambda x:(x['coverage_weighted_yprr'],x['sample_routes']),reverse=True)
    return {'status':'READY' if result else 'NO_QUALIFIED_MATCHUPS','matchups':result,'count':len(result),
        'notes':['Opponent rows are possible matchups, not verified scheduled games. Filter by the actual upcoming opponent.',
                 'YPRR/TPRR by coverage need charted route-level data; NFL weekly box scores alone are insufficient.',
                 'A high-quality player can still be a poor bet if the sportsbook line already prices in the matchup.'],
        'odds_api_credits':0}
