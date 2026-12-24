"""Week 16 game-day odds updates: on each game day, pull lines for THAT DAY'S games only.

Leave it running in a Terminal window (it keeps the Mac awake with caffeinate):
  python3 backend/game_day_update.py            # waits, runs each game day at its time
  python3 backend/game_day_update.py --now      # run today's update right now (once)
  python3 backend/game_day_update.py --plan     # free: show the schedule and what's done

Each run (once per day, never twice):
  1. Game lines (moneyline/spread/total) - one request, about 3 credits no matter how many games.
  2. Player props + 1st-quarter lines for games kicking off TODAY (Eastern) that haven't started.
Other days' games are never touched. Hard cap per day: --max-credits (default 250).
"""
import argparse, json, time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import odds_feed
from config import ODDS_API_KEY, ODDS_BOOKMAKERS
from update_sunday_props import MARKETS as PROP_MARKETS
Q1_MARKETS = ['h2h_q1', 'spreads_q1', 'totals_q1', 'team_totals_q1', 'player_pass_yds_q1']  # same as first_quarter.MARKETS

ET = ZoneInfo('America/New_York')
PROP_BOOKS = 'pinnacle,novig,prophetx,betonlineag,fanduel,draftkings,betmgm,betrivers'
ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / 'data' / 'game_day_runs.json'
LOG = ROOT / 'data' / 'game_day_log.txt'

# Week 16 game days (Eastern). Run time = a few hours before the first kickoff.
# Week 16 credit budget (~110 left until the reset; 7 games x ~10 props + ~3 lines/day = ~85): props only for the games in PROPS_FOR,
# no 1st-quarter lines. Lines-only days cost ~3 credits. Edit PROPS_FOR to change which games get props.
SCHEDULE = {
    '2026-12-24': ('17:00', 'Thu: Texans @ Eagles'),
    '2026-12-25': ('10:00', 'Fri Christmas: GB@CHI, BUF@DEN, LA@SEA'),
    '2026-12-26': ('12:00', 'Sat: CIN@IND (lines only), WAS@MIN'),
    '2026-12-27': ('10:00', 'Sun: 9 games (props only SF@KC, JAX@DAL)'),
    '2026-12-28': ('17:00', 'Mon: Giants @ Lions (lines only)'),
}
# Home teams whose games get player props this week (match on Odds API home_team name).
PROPS_FOR = ['Philadelphia Eagles', 'Chicago Bears', 'Denver Broncos', 'Seattle Seahawks',
             'Minnesota Vikings', 'Kansas City Chiefs', 'Dallas Cowboys']
PULL_Q1 = False


def log(msg):
    line = f"{datetime.now(ET).strftime('%a %m/%d %I:%M%p')}  {msg}"
    print(line, flush=True)
    with LOG.open('a') as f:
        f.write(line + '\n')


def state():
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {}


def save_state(s):
    STATE.write_text(json.dumps(s, indent=2))


def kickoff(e):
    return datetime.fromisoformat(e['commence_time'].replace('Z', '+00:00'))


def run_day(day, max_credits):
    if not ODDS_API_KEY:
        log('STOPPED: no Odds API key in backend/.env. 0 credits used.')
        return False
    spent = 0
    now = datetime.now(timezone.utc)
    log(f'=== Game-day update for {day} ===')
    # 1. game lines (flat cost, one request)
    try:
        r = odds_feed.manual_update('featured')
        spent += int(r.get('last_cost') or 0)
        log(f"Game lines saved. cost {r.get('last_cost')}, remaining {r.get('remaining')}")
    except Exception as exc:
        log(f'Game lines not refreshed ({exc}). Using the last saved lines to find today\'s games.')
    f = odds_feed.featured()
    games = []
    for e in f.get('data', []) if f.get('ok') else []:
        try:
            ko = kickoff(e)
        except (KeyError, TypeError, ValueError):
            continue
        if ko > now and ko.astimezone(ET).date().isoformat() == day:
            games.append(e)
    games.sort(key=lambda e: e['commence_time'])
    if not games:
        log('No games left today in the saved lines. Nothing else pulled.')
        return True
    log(f'{len(games)} game(s) today: ' + '; '.join(f"{e.get('away_team')} @ {e.get('home_team')}" for e in games))
    cost = {'props': len(PROP_MARKETS), 'q1': len(Q1_MARKETS)}
    q1_books = ','.join([b.strip() for b in ODDS_BOOKMAKERS.split(',') if b.strip()][:10])
    kinds = ('props', 'q1') if PULL_Q1 else ('props',)
    for e in games:
        if e.get('home_team') not in PROPS_FOR:
            log(f"  lines only (week 16 budget): {e.get('away_team')} @ {e.get('home_team')}")
            continue
        for kind in kinds:
            if spent + cost[kind] > max_credits:
                log(f'Credit cap {max_credits} reached. Stopping. Credits used today: {spent}')
                return True
            try:
                if kind == 'props':
                    r = odds_feed.manual_update('props', e['id'], markets=PROP_MARKETS, bookmakers=PROP_BOOKS)
                else:
                    r = odds_feed.manual_update('q1', e['id'], markets=Q1_MARKETS, bookmakers=q1_books)
            except Exception as exc:
                log(f"  skipped {kind} {e.get('away_team')} @ {e.get('home_team')}: {exc}")
                continue
            try:
                spent += int(r.get('last_cost'))
            except (TypeError, ValueError):
                log('STOPPED: provider did not report a cost, so the cap cannot be enforced.')
                return True
            d = r.get('data') or {}
            n = sum(len(m.get('outcomes', [])) for b in d.get('bookmakers', []) for m in b.get('markets', []))
            log(f"  {kind:<5} {e.get('away_team')} @ {e.get('home_team')}: {n} prices, cost {r.get('last_cost')}, remaining {r.get('remaining')}")
    log(f'Done. Credits used today: {spent}. Refresh the dashboard tabs to see it.')
    return True


def plan():
    s = state()
    for day, (t, what) in SCHEDULE.items():
        done = s.get(day)
        print(f"{day} {t} ET  {what:<62} {'DONE ' + done if done else 'waiting'}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--now', action='store_true', help="Run today's update now (once), then exit")
    p.add_argument('--plan', action='store_true', help='Show the schedule; 0 credits')
    p.add_argument('--max-credits', type=int, default=250)
    a = p.parse_args()
    if a.plan:
        return plan()
    if not ODDS_API_KEY:
        raise SystemExit('No Odds API key found in backend/.env. 0 credits used.')
    if a.now:
        day = datetime.now(ET).date().isoformat()
        if day in state():
            print(f"Today's update already ran at {state()[day]}. Nothing pulled, 0 credits.")
            return
        if run_day(day, a.max_credits):
            s = state(); s[day] = datetime.now(ET).strftime('%I:%M%p'); save_state(s)
        return
    print('Week 16 game-day updates are scheduled. Leave this window open (Mac plugged in).')
    plan()
    print('\nWaiting... (press Ctrl+C to stop)\n', flush=True)
    while True:
        now = datetime.now(ET)
        day = now.date().isoformat()
        s = state()
        if day in SCHEDULE and day not in s:
            hh, mm = map(int, SCHEDULE[day][0].split(':'))
            if (now.hour, now.minute) >= (hh, mm):
                if run_day(day, a.max_credits):
                    s = state(); s[day] = now.strftime('%I:%M%p'); save_state(s)
        if all(d in state() for d in SCHEDULE):
            print('All week 16 game days are done. You can close this window.')
            return
        time.sleep(60)  # wall-clock check each minute, so it catches up right after the Mac wakes


if __name__ == '__main__':
    main()
