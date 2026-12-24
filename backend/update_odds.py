"""Manual-only odds refresh; never called by the website."""
import argparse
import odds_feed
p=argparse.ArgumentParser(description='Explicit paid sportsbook refresh with confirmation.')
g=p.add_mutually_exclusive_group()
g.add_argument('--tonight-props',action='store_true',help='Four core prop markets for tonight only.')
g.add_argument('--props',metavar='EVENT_ID',help='Four core prop markets for a specified event.')
g.add_argument('--events',action='store_true',help='Fetch event listing.')
a=p.parse_args()
try:
    event=odds_feed.tonight_event() if a.tonight_props else None
    eid=event['id'] if event else a.props
    kind='props' if eid else 'events' if a.events else 'featured'
    if event:
        print('Tonight:',event.get('away_team'),'@',event.get('home_team'),event.get('commence_time'))
        print('Markets:',', '.join(odds_feed.PROP_MARKETS))
    if kind=='featured':
        from config import ODDS_BOOKMAKERS
        n=len([b for b in ODDS_BOOKMAKERS.split(',') if b.strip()]) or 1
        print('Books:',ODDS_BOOKMAKERS or '(region default)')
        print('Expected cost: about',3*((n+9)//10),'credits (3 markets: moneyline, spread, total).')
    print('WARNING: This makes ONE paid API request; the provider may charge MULTIPLE credits for the selected markets.')
    print('Exact cost is not known in advance. Check your provider quota before proceeding.')
    if input('Type YES to proceed: ').strip()!='YES':raise SystemExit('Cancelled. No request made.')
    r=odds_feed.manual_update(kind,eid)
    print('Saved:',kind,'at',r.get('fetched_at'),'total used:',r.get('used'),'remaining:',r.get('remaining'),'last request cost:',r.get('last_cost'))
except Exception as e:
    raise SystemExit(str(e))
