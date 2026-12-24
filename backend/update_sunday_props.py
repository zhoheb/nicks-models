"""Explicit, budget-limited Sunday prop cache refresh. No network until YES confirmation."""
import argparse, json, sys
from datetime import datetime, timezone, date
from zoneinfo import ZoneInfo
from pathlib import Path
import odds_feed

MARKETS = [
 'player_pass_yds','player_pass_attempts','player_pass_completions','player_pass_tds','player_pass_interceptions',
 'player_reception_yds','player_receptions','player_reception_tds',
 'player_rush_yds','player_rush_attempts','player_rush_tds','player_anytime_td',
]
EASTERN=ZoneInfo('America/New_York')

def main():
 p=argparse.ArgumentParser(description='Sunday-only player prop refresh; explicit paid confirmation and credit cap.')
 p.add_argument('--date',default='2026-10-11',help='NFL Eastern game date (YYYY-MM-DD)')
 p.add_argument('--max-credits',type=int,default=60,help='Maximum estimated total credits to authorize (default 60)')
 p.add_argument('--max-games',type=int,default=14)
 p.add_argument('--books',default='pinnacle,novig,prophetx,betonlineag,fanduel,draftkings,betmgm,betrivers',help='Up to 10 books; sharp books first so the Betting Board can devig props')
 p.add_argument('--dry-run',action='store_true',help='Show slate and estimate without paid calls')
 a=p.parse_args()
 day=date.fromisoformat(a.date)
 if a.max_credits<1 or a.max_games<1: p.error('Limits must be positive')
 f=odds_feed.featured()
 if not f.get('ok'):raise SystemExit('No cached game odds. First run python3 backend/update_odds.py to populate the schedule.')
 games=[]
 for e in f.get('data',[]):
  try:
   kickoff=datetime.fromisoformat(e['commence_time'].replace('Z','+00:00'))
   if kickoff.astimezone(EASTERN).date()==day and kickoff>datetime.now(timezone.utc):games.append(e)
  except (KeyError,TypeError,ValueError):continue
 games=sorted(games,key=lambda e:e['commence_time'])[:a.max_games]
 if not games:raise SystemExit('No upcoming games for this date in cached game odds. No paid calls made.')
 # Odds API costs are per market per region/bookmaker group; actual bill may vary.
 # Bookmakers are restricted to one group (<=10), preventing unexpected group multipliers.
 books=[x.strip() for x in a.books.split(',') if x.strip()]
 if len(books)>10:raise SystemExit('Maximum 10 bookmakers per request.')
 estimated=len(games)*len(MARKETS)
 print(f'NFL date: {day}; games: {len(games)}; markets/game: {len(MARKETS)}; bookmakers: {",".join(books)}')
 for e in games:print(' ',e.get('away_team'),'@',e.get('home_team'),e['commence_time'])
 print('UPPER-BOUND PLANNING ESTIMATE:',estimated,'credits (actual may differ; charged per returned market/bookmaker group).')
 print('Authorized credit budget:',a.max_credits,'credits. Already cached games will be skipped.')
 pending=[]
 for e in games:
  path=odds_feed._file('props',e['id'])
  if path.exists():
   print('SKIP cached:',e.get('away_team'),'@',e.get('home_team'))
  else:pending.append(e)
 if not pending:print('All selected games already cached; 0 paid requests.');return
 pending_est=len(pending)*len(MARKETS)
 print('Pending games:',len(pending),'estimated worst-case planning cost:',pending_est)
 if pending_est>a.max_credits:raise SystemExit('Budget limit exceeded. No paid calls made. Increase --max-credits only if you explicitly accept the risk, or lower --max-games.')
 if a.dry_run:print('DRY RUN: 0 paid requests.');return
 if input(f'Type YES to authorize up to {len(pending)} event requests (estimated {pending_est} credits): ').strip()!='YES':raise SystemExit('Cancelled; 0 paid requests.')
 spent=0
 for e in pending:
  if spent+len(MARKETS)>a.max_credits:
   print('Stopping: remaining credit budget insufficient.');break
  try:
   r=odds_feed.manual_update('props',e['id'],markets=MARKETS,bookmakers=','.join(books))
  except Exception as exc:
   print('STOPPED on provider error:',str(exc));break
  cost=r.get('last_cost')
  try:spent+=int(cost)
  except (TypeError,ValueError):
   print('STOPPED: provider did not report credit cost; cannot enforce budget safely.');break
  print('SAVED',e.get('away_team'),'@',e.get('home_team'),'cost:',cost,'remaining:',r.get('remaining'),'total this run:',spent)
  if spent>=a.max_credits:break
 print('Finished. Credits reported used this run:',spent)

if __name__=='__main__':main()
