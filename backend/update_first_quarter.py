"""Explicit, budget-capped 1st-quarter odds refresh for the 1st Quarter tab. No network until YES."""
import argparse
from datetime import datetime, timezone, date
from zoneinfo import ZoneInfo
import odds_feed
from config import ODDS_BOOKMAKERS
from first_quarter import MARKETS

EASTERN = ZoneInfo('America/New_York')


def main():
    p = argparse.ArgumentParser(description='1st-quarter lines (ML, spread, total, team totals, QB 1Q pass yards) per game.')
    p.add_argument('--date', required=True, help='NFL Eastern game date (YYYY-MM-DD)')
    p.add_argument('--max-credits', type=int, default=40, help='Maximum estimated credits to authorize (default 40)')
    p.add_argument('--max-games', type=int, default=16)
    p.add_argument('--books', default=ODDS_BOOKMAKERS, help='Up to 10 books (default: same list as game lines)')
    p.add_argument('--dry-run', action='store_true', help='Show the slate and cost without paid calls')
    a = p.parse_args()
    day = date.fromisoformat(a.date)
    f = odds_feed.featured()
    if not f.get('ok'):
        raise SystemExit('No cached game odds. First run python3 backend/update_odds.py (about 3 credits).')
    games = []
    for e in f.get('data', []):
        try:
            kickoff = datetime.fromisoformat(e['commence_time'].replace('Z', '+00:00'))
            if kickoff.astimezone(EASTERN).date() == day and kickoff > datetime.now(timezone.utc):
                games.append(e)
        except (KeyError, TypeError, ValueError):
            continue
    games = sorted(games, key=lambda e: e['commence_time'])[:a.max_games]
    if not games:
        raise SystemExit('No upcoming games for this date in cached game odds. No paid calls made.')
    books = [x.strip() for x in a.books.split(',') if x.strip()]
    if len(books) > 10:
        raise SystemExit('Maximum 10 bookmakers per request.')
    pending = [e for e in games if not odds_feed._file('q1', e['id']).exists()
               or (datetime.now(timezone.utc).timestamp() - odds_feed._file('q1', e['id']).stat().st_mtime) >= 3600]
    est = len(pending) * len(MARKETS)
    print(f'Date {day}: {len(games)} games; markets/game: {len(MARKETS)} ({", ".join(MARKETS)})')
    for e in games:
        print(' ', e.get('away_team'), '@', e.get('home_team'), e['commence_time'], '' if e in pending else '(pulled within the hour, skipped)')
    print(f'Worst-case cost: {est} credits (you are only charged for markets the books actually return).')
    if not pending:
        print('Nothing to pull; 0 credits.'); return
    if est > a.max_credits:
        raise SystemExit(f'That is over your --max-credits {a.max_credits}. No paid calls made. Raise it or lower --max-games.')
    if a.dry_run:
        print('DRY RUN: 0 paid requests.'); return
    if input(f'Type YES to pull 1Q lines for {len(pending)} games (up to {est} credits): ').strip() != 'YES':
        raise SystemExit('Cancelled; 0 paid requests.')
    spent = 0
    for e in pending:
        if spent + len(MARKETS) > a.max_credits:
            print('Stopping: credit budget reached.'); break
        try:
            r = odds_feed.manual_update('q1', e['id'], markets=MARKETS, bookmakers=','.join(books))
        except Exception as exc:
            print('STOPPED on provider error:', str(exc)); break
        try:
            spent += int(r.get('last_cost'))
        except (TypeError, ValueError):
            print('STOPPED: provider did not report the credit cost; cannot enforce the budget safely.'); break
        print('SAVED', e.get('away_team'), '@', e.get('home_team'), 'cost:', r.get('last_cost'), 'remaining:', r.get('remaining'))
    print('Done. Credits used this run:', spent)


if __name__ == '__main__':
    main()
