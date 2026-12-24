"""Read-only, disk-backed odds. Only explicit CLI updates contact the provider."""
import json, os, urllib.parse, urllib.request, urllib.error, tempfile
from pathlib import Path
from datetime import datetime, timezone
from config import ODDS_API_KEY, ODDS_REGIONS, ODDS_BOOKMAKERS, SPORT
BASE='https://api.the-odds-api.com/v4'
CACHE=Path(__file__).resolve().parent.parent/'data'/'odds_cache'
PROP_BOOKMAKERS='fanduel,draftkings'
PROP_MARKETS=['player_pass_yds','player_rush_yds','player_reception_yds','player_receptions']
def _file(kind,event_id=None):
    if kind=='featured': return CACHE/'featured.json'
    if kind=='events': return CACHE/'events.json'
    if not event_id or not str(event_id).replace('-','').isalnum(): raise ValueError('Invalid event ID')
    return CACHE/(f'q1_{event_id}.json' if kind=='q1' else f'props_{event_id}.json')
def _read(kind,event_id=None):
    path=_file(kind,event_id)
    if not path.exists():return {'ok':False,'status':'NOT_FETCHED','message':'No cached odds. Run an explicit manual odds update.','data':[]}
    try:
        obj=json.loads(path.read_text());obj['status']='CACHED';obj['cached_at']=obj.get('fetched_at');return obj
    except Exception as e:return {'ok':False,'status':'CACHE_ERROR','message':str(e),'data':[]}
def featured():return _read('featured')
def events():return _read('events')
def props(event_id):return _read('props',event_id)
def prop_board(event_id):
    r=props(event_id)
    if not r.get('ok'):return {**r,'rows':[]}
    rows=[]
    for b in (r.get('data') or {}).get('bookmakers',[]):
        for m in b.get('markets',[]):
            for o in m.get('outcomes',[]):
                rows.append({'book':b.get('title') or b.get('key'),'book_key':b.get('key'),'market':m.get('key'),'player':o.get('description'),'side':o.get('name'),'line':o.get('point'),'price':o.get('price'),'last_update':m.get('last_update') or b.get('last_update')})
    return {**r,'rows':rows}
def _fetch(path,params):
    if not ODDS_API_KEY:raise RuntimeError('Missing ODDS_API_KEY in backend/.env')
    params={**params,'apiKey':ODDS_API_KEY}
    url=BASE+path+'?'+urllib.parse.urlencode(params)
    try:
        response=urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'NFL-Edge/4.8'}),timeout=25)
    except urllib.error.HTTPError as e:
        try:body=e.read().decode()[:300]
        except Exception:body=''
        raise RuntimeError(f'Odds API said HTTP {e.code}: {body or e.reason}') from None
    with response:
        return {'ok':True,'status':'CACHED','data':json.loads(response.read()),'fetched_at':datetime.now(timezone.utc).isoformat(),'remaining':response.headers.get('x-requests-remaining'),'used':response.headers.get('x-requests-used'),'last_cost':response.headers.get('x-requests-last')}
def tonight_event():
    """Select an NFL game starting today in US Eastern time from cached game odds."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    now=datetime.now(timezone.utc)
    today=now.astimezone(ZoneInfo('America/New_York')).date()
    cached=featured()
    if not cached.get('ok'):
        raise RuntimeError('No cached game odds. First update all-game odds manually.')
    eligible=[]
    for e in cached.get('data',[]):
        try:
            kickoff=datetime.fromisoformat(e['commence_time'].replace('Z','+00:00'))
            if kickoff.astimezone(ZoneInfo('America/New_York')).date()==today and kickoff>now:
                eligible.append((kickoff,e))
        except (ValueError,KeyError,TypeError):
            continue
    if not eligible:
        raise RuntimeError('No upcoming NFL game tonight in cached odds. No paid request made.')
    eligible.sort(key=lambda item:item[0])
    if len(eligible)>1:
        raise RuntimeError('Multiple games tonight. Specify an event ID instead; no paid request made.')
    return eligible[0][1]

def manual_update(kind='featured',event_id=None,markets=None,bookmakers=None):
    """Explicit CLI only. Enforce 60-minute cooldown across process restarts."""
    path=_file(kind,event_id)
    if path.exists():
        age=datetime.now(timezone.utc).timestamp()-path.stat().st_mtime
        if age<3600:raise RuntimeError(f'Cooldown: wait {int((3600-age)/60)+1} minutes before updating this market again.')
    params={'regions':ODDS_REGIONS,'oddsFormat':'american'}
    if ODDS_BOOKMAKERS:params['bookmakers']=ODDS_BOOKMAKERS
    if kind=='featured':
        params['markets']='h2h,spreads,totals';route=f'/sports/{SPORT}/odds'
    elif kind=='events':route=f'/sports/{SPORT}/events'
    else:
        params['markets']=','.join(markets or PROP_MARKETS);params['bookmakers']=bookmakers or PROP_BOOKMAKERS;route=f'/sports/{SPORT}/events/{event_id}/odds'
    result=_fetch(route,params)
    CACHE.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=str(CACHE),prefix='.odds_')
    try:
        with os.fdopen(fd,'w') as f:json.dump(result,f)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
    if kind=='featured':
        hist=CACHE/'history';hist.mkdir(exist_ok=True)
        (hist/f"featured_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json").write_text(json.dumps(result))
    return result


def coverage(days=7):
    """V5.5: what is cached for each upcoming game (free; reads files only)."""
    now=datetime.now(timezone.utc)
    f=featured()
    out={'game_lines':bool(f.get('ok')),'game_lines_at':f.get('fetched_at'),'games':[]}
    for e in f.get('data',[]) if f.get('ok') else []:
        try:
            ko=datetime.fromisoformat(e['commence_time'].replace('Z','+00:00'))
        except (KeyError,TypeError,ValueError):
            continue
        if ko<=now or (ko-now).days>=days:
            continue
        row={'game':f"{e.get('away_team')} @ {e.get('home_team')}",'commence_time':e['commence_time'],'id':e.get('id')}
        for kind in ('props','q1'):
            r=_read(kind,e.get('id'))
            d=r.get('data') if r.get('ok') else None
            books=(d or {}).get('bookmakers',[]) if isinstance(d,dict) else []
            lines=sum(len(m.get('outcomes',[])) for b in books for m in b.get('markets',[]))
            age=None
            if r.get('fetched_at'):
                try:age=round((now-datetime.fromisoformat(r['fetched_at'])).total_seconds()/3600,1)
                except ValueError:pass
            row[kind]={'cached':bool(r.get('ok')),'books':len(books),'lines':lines,'age_hours':age,
                       'book_names':sorted({b.get('key') for b in books})}
        out['games'].append(row)
    out['games'].sort(key=lambda g:g['commence_time'])
    out['upcoming']=len(out['games'])
    out['with_props']=sum(1 for g in out['games'] if g['props']['lines'])
    out['with_q1']=sum(1 for g in out['games'] if g['q1']['lines'])
    return out
