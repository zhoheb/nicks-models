"""V5.5: one command for the Player Unders, player props and 1st Quarter tabs.

Pulls player props and/or 1st-quarter lines for every upcoming game this NFL week
(Thursday through Monday), or one date with --date. Free check first with --dry-run,
then type YES. Games pulled in the last few hours are skipped so you don't pay twice.

  python3 backend/update_week_extras.py --dry-run          # free: shows games + cost
  python3 backend/update_week_extras.py                    # props + 1Q, asks YES
  python3 backend/update_week_extras.py --only q1          # just 1st quarter
  python3 backend/update_week_extras.py --status           # free: what's cached now
"""
import argparse
from datetime import datetime, timezone, timedelta, date
from zoneinfo import ZoneInfo
import odds_feed
from config import ODDS_BOOKMAKERS
from update_sunday_props import MARKETS as PROP_MARKETS
from first_quarter import MARKETS as Q1_MARKETS

EASTERN = ZoneInfo('America/New_York')
PROP_BOOKS = 'pinnacle,novig,prophetx,betonlineag,fanduel,draftkings,betmgm,betrivers'


def week_end(now):
    """Next Tuesday 6am Eastern: the end of the current NFL week."""
    et = now.astimezone(EASTERN)
    days = (1 - et.weekday()) % 7 or 7
    end = (et + timedelta(days=days)).replace(hour=6, minute=0, second=0, microsecond=0)
    return end.astimezone(timezone.utc)


def status():
    c = odds_feed.coverage(days=8)
    if not c['game_lines']:
        print('No game lines cached yet. Run: python3 backend/update_odds.py'); return
    print(f"Game lines pulled: {c['game_lines_at']}")
    print(f"Upcoming games: {c['upcoming']} · with player props: {c['with_props']} · with 1Q lines: {c['with_q1']}\n")
    for g in c['games']:
        ko = datetime.fromisoformat(g['commence_time'].replace('Z', '+00:00')).astimezone(EASTERN).strftime('%a %m/%d %I:%M%p')
        def cell(x):
            if not x['cached']:
                return 'not pulled'
            if not x['lines']:
                return f"pulled {x['age_hours']}h ago but books had NO lines yet"
            return f"{x['lines']} prices from {x['books']} books ({x['age_hours']}h ago)"
        print(f"{ko}  {g['game']}\n    props: {cell(g['props'])}\n    1Q:    {cell(g['q1'])}")


def main():
    p = argparse.ArgumentParser(description='Player props + 1st-quarter lines for this NFL week (credit-capped).')
    p.add_argument('--date', help='Only this Eastern date (YYYY-MM-DD). Default: every upcoming game this week')
    p.add_argument('--only', choices=['props', 'q1'], help='Pull only player props or only 1st-quarter lines')
    p.add_argument('--max-credits', type=int, default=300, help='Hard cap on estimated credits (default 300)')
    p.add_argument('--max-games', type=int, default=16)
    p.add_argument('--refresh-hours', type=float, default=6, help='Re-pull a game only if its cache is older than this (default 6)')
    p.add_argument('--dry-run', action='store_true', help='Show games and cost; 0 credits')
    p.add_argument('--status', action='store_true', help="Show what's cached for each upcoming game; 0 credits")
    a = p.parse_args()
    if a.status:
        return status()
    f = odds_feed.featured()
    if not f.get('ok'):
        raise SystemExit('No cached game lines. First run: python3 backend/update_odds.py (about 3 credits).')
    now = datetime.now(timezone.utc)
    end = week_end(now)
    day = date.fromisoformat(a.date) if a.date else None
    games = []
    for e in f.get('data', []):
        try:
            ko = datetime.fromisoformat(e['commence_time'].replace('Z', '+00:00'))
        except (KeyError, TypeError, ValueError):
            continue
        if ko <= now:
            continue
        if (day and ko.astimezone(EASTERN).date() == day) or (not day and ko < end):
            games.append(e)
    games = sorted(games, key=lambda e: e['commence_time'])[:a.max_games]
    if not games:
        raise SystemExit('No upcoming games found in your cached game lines. Run python3 backend/update_odds.py first '
                         '(your game lines may be from last week). No paid calls made.')
    kinds = [k for k in ('props', 'q1') if not a.only or a.only == k]
    plan = []
    for e in games:
        for kind in kinds:
            path = odds_feed._file(kind, e['id'])
            cached = odds_feed._read(kind, e['id'])
            d = cached.get('data') if cached.get('ok') else None
            empty = not (isinstance(d, dict) and any(b.get('markets') for b in d.get('bookmakers', [])))
            age_h = (now.timestamp() - path.stat().st_mtime) / 3600 if path.exists() else None
            # 60-minute provider cooldown is enforced by odds_feed; empty caches retry after an hour.
            if age_h is None or age_h >= a.refresh_hours or (empty and age_h >= 1):
                plan.append((e, kind))
    print(f"{len(games)} upcoming games{' on ' + str(day) if day else ' this week'}:")
    for e in games:
        ko = datetime.fromisoformat(e['commence_time'].replace('Z', '+00:00')).astimezone(EASTERN).strftime('%a %m/%d %I:%M%p')
        todo = [k for (x, k) in plan if x is e]
        print(f"  {ko}  {e.get('away_team')} @ {e.get('home_team')}  ->  {', '.join(todo) if todo else 'already fresh, skipped'}")
    cost = {'props': len(PROP_MARKETS), 'q1': len(Q1_MARKETS)}
    est = sum(cost[k] for _, k in plan)
    print(f"\nWorst-case cost: {est} credits (props {cost['props']}/game, 1Q {cost['q1']}/game; you're only charged for markets books return).")
    if not plan:
        print('Nothing to pull; 0 credits.'); return
    if est > a.max_credits:
        raise SystemExit(f'That is over --max-credits {a.max_credits}. No paid calls made. Raise it, use --only, or --max-games.')
    if a.dry_run:
        print('DRY RUN: 0 credits used.'); return
    if input(f'Type YES to pull {len(plan)} requests (up to {est} credits): ').strip() != 'YES':
        raise SystemExit('Cancelled; 0 credits used.')
    spent = 0
    for e, kind in plan:
        if spent + cost[kind] > a.max_credits:
            print('Stopping: credit cap reached.'); break
        try:
            if kind == 'props':
                r = odds_feed.manual_update('props', e['id'], markets=PROP_MARKETS, bookmakers=PROP_BOOKS)
            else:
                books = ','.join([b.strip() for b in ODDS_BOOKMAKERS.split(',') if b.strip()][:10])
                r = odds_feed.manual_update('q1', e['id'], markets=Q1_MARKETS, bookmakers=books)
        except Exception as exc:
            print(f"  SKIPPED {kind} {e.get('away_team')} @ {e.get('home_team')}: {exc}")
            continue
        try:
            spent += int(r.get('last_cost'))
        except (TypeError, ValueError):
            print('STOPPED: provider did not report the credit cost; cannot enforce the cap safely.'); break
        d = r.get('data') or {}
        n = sum(len(m.get('outcomes', [])) for b in d.get('bookmakers', []) for m in b.get('markets', []))
        note = '' if n else '  (books have not posted these yet; try again closer to kickoff)'
        print(f"  SAVED {kind:<5} {e.get('away_team')} @ {e.get('home_team')}: {n} prices, cost {r.get('last_cost')}, "
              f"remaining {r.get('remaining')}{note}")
    print(f'Done. Credits used this run: {spent}. Open the dashboard and click Refresh on the tab.')


if __name__ == '__main__':
    main()
