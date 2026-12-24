"""Coverage + alignment diagnostics. No network calls or invented metrics."""
import csv
from pathlib import Path
DATA=Path(__file__).resolve().parent.parent/'data'

def read(name, required):
    path=DATA/name
    if not path.exists(): return [],f"Missing {name}"
    with path.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        if not set(required).issubset(reader.fieldnames or []):return [],f"{name} missing columns: {sorted(set(required)-set(reader.fieldnames or []))}"
        return list(reader),None

def num(row,key):
    try:return float(row[key])
    except (ValueError,TypeError,KeyError):return None

def analyze():
    player,pe=read('coverage_player_splits.csv',('player','team','season','coverage','routes','targets','yards','source'))
    defense,de=read('coverage_team_rates.csv',('team','season','zone_rate','man_rate','coverage_snaps','source'))
    alignment,ae=read('receiver_alignment.csv',('player','team','season','slot_route_share','outside_route_share','source'))
    defensive_alignment,dae=read('defense_alignment.csv',('team','season','slot_yprr_allowed','outside_yprr_allowed','source'))
    if pe or de:return {'status':'MISSING_COVERAGE_DATA','notes':[x for x in (pe,de) if x],'rows':[]}
    groups={}
    for r in player:
        key=(r['player'].strip(),r['team'].strip().upper(),r['season'].strip())
        cov=r['coverage'].strip().lower()
        if cov in ('man','zone'):groups.setdefault(key,{})[cov]=r
    aindex={(r['player'].strip(),r['team'].strip().upper(),r['season'].strip()):r for r in alignment}
    dindex={(r['team'].strip().upper(),r['season'].strip()):r for r in defensive_alignment}
    results=[]
    for (name,team,season),splits in groups.items():
        if not {'man','zone'}.issubset(splits):continue
        values={}
        for cov in ('man','zone'):
            r=splits[cov]; routes=num(r,'routes');targets=num(r,'targets');yards=num(r,'yards')
            catches=num(r,'receptions') if 'receptions' in r else None
            if None in (routes,targets,yards) or routes<30 or targets<0 or yards<0 or targets>routes or (catches is not None and not 0<=catches<=targets):break
            values[cov]={'routes':routes,'tprr':targets/routes,'yprr':yards/routes,'catch_rate':catches/targets if catches is not None and targets>0 else None}
        if len(values)!=2:continue
        season_yprr=sum(values[c]['yprr']*values[c]['routes'] for c in values)/sum(values[c]['routes'] for c in values)
        for d in defense:
            opp=d['team'].strip().upper()
            if opp==team or d['season'].strip()!=season:continue
            zone,man,snaps=(num(d,k) for k in ('zone_rate','man_rate','coverage_snaps'))
            if None in (zone,man,snaps) or snaps<100 or not 0<=zone<=1 or not 0<=man<=1 or abs(zone+man-1)>.05:continue
            weighted_yprr=zone*values['zone']['yprr']+man*values['man']['yprr']
            weighted_tprr=zone*values['zone']['tprr']+man*values['man']['tprr']
            a=aindex.get((name,team,season));da=dindex.get((opp,season)); alignment_fit=None
            if a and da:
                slot,outside=num(a,'slot_route_share'),num(a,'outside_route_share')
                slot_allowed,outside_allowed=num(da,'slot_yprr_allowed'),num(da,'outside_yprr_allowed')
                if None not in (slot,outside,slot_allowed,outside_allowed) and 0<=slot<=1 and 0<=outside<=1 and abs(slot+outside-1)<=.05 and slot_allowed>=0 and outside_allowed>=0:
                    alignment_fit=round(slot*slot_allowed+outside*outside_allowed,3)
            # A descriptive comparison, not a calibrated adjustment or betting edge.
            results.append({'player':name,'team':team,'opponent':opp,'season':season,
                'zone_tprr':round(values['zone']['tprr'],3),'man_tprr':round(values['man']['tprr'],3),
                'zone_yprr':round(values['zone']['yprr'],3),'man_yprr':round(values['man']['yprr'],3),
                'zone_catch_rate':round(values['zone']['catch_rate'],3) if values['zone']['catch_rate'] is not None else None,
                'man_catch_rate':round(values['man']['catch_rate'],3) if values['man']['catch_rate'] is not None else None,
                'defense_zone_rate':zone,'defense_man_rate':man,'defense_blitz_rate':num(d,'blitz_rate'),
                'coverage_weighted_yprr':round(weighted_yprr,3),'coverage_weighted_tprr':round(weighted_tprr,3),
                'season_yprr_from_splits':round(season_yprr,3),'coverage_yprr_delta':round(weighted_yprr-season_yprr,3),
                'alignment_yprr_allowed':alignment_fit,'routes_sample':int(sum(values[c]['routes'] for c in values)),
                'source_player':splits['zone']['source'],'source_defense':d['source'],
                'data_flags':(['No catch-rate charting'] if any(values[c]['catch_rate'] is None for c in values) else [])+(['No aligned slot/outside charting'] if alignment_fit is None else []),
                'status':'DESCRIPTIVE_ONLY'})
    results.sort(key=lambda r:(r['coverage_yprr_delta'],r['routes_sample']),reverse=True)
    return {'status':'READY' if results else 'NO_QUALIFIED_MATCHUPS','rows':results,'count':len(results),
        'notes':['Possible opponents, not verified future games; do not treat as scheduled matchups.',
        'Requires sourced coverage charting. Never infer man/zone splits from box scores.',
        'A favorable coverage split does not establish an Over probability or positive expected value.',
        'Missing optional alignment files: '+', '.join(x for x in (ae,dae) if x) if ae or dae else 'Alignment inputs available'],
        'odds_api_credits':0}
