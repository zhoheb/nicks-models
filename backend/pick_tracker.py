"""V5.4 pick records for the Betting Board. Every BET the board shows is saved once (insert-only),
then graded automatically from nflverse final scores and player stats. Records are kept per grade
(5/5, 4/5, ...). No Odds API credits: closing prices come from whatever odds are already cached.

Units: 1 unit = 1% of bankroll. "Flat" results stake 1 unit on every pick; "Kelly" results use the
stake the board suggested when the pick was logged.
"""
import json
import time
import unicodedata
import re
from datetime import datetime, timedelta, timezone

import store
import market_engine as me
import odds_feed
from best_bets import TEAM

ABBR = {v: k for k, v in TEAM.items() if k not in ('LAR', 'WSH')}
STAT_COLS = {  # prop market -> nflverse weekly stat column(s)
    'passing_yards': ['passing_yards'], 'passing_attempts': ['attempts', 'passing_attempts'],
    'passing_completions': ['completions', 'passing_completions'], 'passing_tds': ['passing_tds'],
    'passing_interceptions': ['passing_interceptions', 'interceptions'], 'rushing_yards': ['rushing_yards'],
    'rushing_attempts': ['carries', 'rushing_attempts'], 'receptions': ['receptions'],
    'receiving_yards': ['receiving_yards'],
}
GRADE_AFTER_HOURS = 4  # try grading this long after kickoff


def _now():
    return datetime.now(timezone.utc)


def init():
    store.init()
    with store.conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS board_picks(
          id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, pick_key TEXT NOT NULL UNIQUE,
          event_id TEXT, commence_time TEXT, game TEXT, home_team TEXT, away_team TEXT,
          market TEXT, selection TEXT, line REAL, player TEXT, player_team TEXT, bet TEXT,
          book TEXT, price REAL, grade INTEGER, grade_score REAL, ev REAL, fair_prob REAL, model_prob REAL,
          stake_pct REAL, units REAL, why_json TEXT,
          close_fair_prob REAL, close_seen_at TEXT, clv REAL,
          actual REAL, result TEXT, profit_units REAL, flat_profit REAL,
          status TEXT DEFAULT 'OPEN', graded_at TEXT, grade_note TEXT);
        """)
        try:  # V6.1: everything the board knew when the pick was saved
            c.execute("ALTER TABLE board_picks ADD COLUMN extra_json TEXT")
        except Exception:
            pass


def _key(b):
    return '|'.join(str(x or '') for x in (b.get('event_id'), b.get('market'), b.get('player'), b.get('selection')))


MAX_PER_TIER = 7  # V5.8: same cap as the Betting Board, per grade, per NFL week
OLD_CAP, NEW_CAP_FROM = 20, '2026-11-24'  # weeks before this keep the old 20-per-grade cap


def _cap_for(week):
    return OLD_CAP if week < NEW_CAP_FROM else MAX_PER_TIER


def _week_key(commence_time):
    """NFL week label = the Tuesday (US Eastern) that starts the week the game is played in."""
    try:
        from zoneinfo import ZoneInfo
        d = datetime.fromisoformat(str(commence_time).replace('Z', '+00:00')).astimezone(ZoneInfo('America/New_York')).date()
    except Exception:
        return 'unknown'
    return (d - timedelta(days=(d.weekday() - 1) % 7)).isoformat()


GAME_DAY_FROM = '2026-12-22'  # V6.2.1: NFL week 16 onward; older weeks keep the plain cap


def _saved_on_game_day(r):
    """True when the pick was saved on its game's own day (US Eastern), before kickoff."""
    try:
        from zoneinfo import ZoneInfo
        et = ZoneInfo('America/New_York')
        ko = datetime.fromisoformat(str(r['commence_time']).replace('Z', '+00:00'))
        made = datetime.fromisoformat(str(r['created_at']).replace('Z', '+00:00'))
        return made < ko and made.astimezone(et).date() == ko.astimezone(et).date()
    except Exception:
        return False


def _capped(rows, cap=None):
    """Keep the first `cap` saved picks of each grade in each NFL week (picks saved before the cap existed)."""
    seen, keep = {}, set()
    for r in sorted(rows, key=lambda r: r['id']):
        k = (_week_key(r.get('commence_time')), r.get('grade'))
        # V6.2.1 game-day BETs bypass weekly per-grade cap (Zach 2026-12-25): always shown, not counted
        if k[0] >= GAME_DAY_FROM and _saved_on_game_day(r):
            keep.add(r['id'])
            continue
        seen[k] = seen.get(k, 0) + 1
        if seen[k] <= (cap or _cap_for(k[0])):
            keep.add(r['id'])
    return [r for r in rows if r['id'] in keep]


def log(bets):
    """Save each BET once, before kickoff, exactly as the board showed it. Returns how many were new.
    V5.6: at most MAX_PER_TIER picks per grade per NFL week, like the board."""
    init()
    now = _now()
    new = 0
    with store.conn() as c:
        counts = {}
        for r in c.execute("SELECT pick_key, commence_time, grade, created_at FROM board_picks"):
            k = (_week_key(r['commence_time']), r['grade'])
            if k[0] >= GAME_DAY_FROM and _saved_on_game_day(r):
                continue  # V6.2.1: game-day picks don't use up the weekly cap
            counts.setdefault(k, set()).add(r['pick_key'])
        for b in bets or []:
            if b.get('verdict') != 'BET' or not b.get('event_id'):
                continue
            try:
                ko = datetime.fromisoformat(b['commence_time'].replace('Z', '+00:00'))
                if ko <= now:
                    continue
            except (KeyError, ValueError, AttributeError):
                continue
            k = (_week_key(b['commence_time']), b.get('grade'))
            saved = counts.setdefault(k, set())
            # V6.2.1 game-day BETs bypass weekly per-grade cap (Zach 2026-12-25)
            from zoneinfo import ZoneInfo
            _et = ZoneInfo('America/New_York')
            game_day = ko.astimezone(_et).date() == now.astimezone(_et).date()
            if not game_day and _key(b) not in saved and len(saved) >= _cap_for(k[0]):
                continue
            if not game_day:
                saved.add(_key(b))
            cur = c.execute("""INSERT OR IGNORE INTO board_picks(created_at,pick_key,event_id,commence_time,game,home_team,away_team,
                market,selection,line,player,player_team,bet,book,price,grade,grade_score,ev,fair_prob,model_prob,stake_pct,units,why_json)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (now.isoformat(), _key(b), b.get('event_id'), b.get('commence_time'), b.get('game'), b.get('home_team'),
                 b.get('away_team'), b.get('market'), b.get('selection'), b.get('line'), b.get('player'), b.get('player_team'),
                 b.get('bet'), b.get('book'), b.get('price'), b.get('grade'), b.get('grade_score'), b.get('ev'),
                 b.get('market_fair_prob'), b.get('model_prob'), b.get('stake_pct'), round(100 * (b.get('stake_pct') or 0), 2),
                 json.dumps(b.get('why', []))))
            new += cur.rowcount
            if cur.rowcount:
                c.execute("UPDATE board_picks SET extra_json=? WHERE pick_key=?", (json.dumps({
                    k: b.get(k) for k in ('projection', 'model_prob', 'true_prob', 'market_fair_prob', 'model_version',
                                          'role', 'snap_share', 'model_projection', 'old_projection', 'defense_tier',
                                          'game_script', 'reference_book', 'reference_line', 'sharp_books', 'stake',
                                          'multiplier', 'last_update')}, default=str), _key(b)))
    return new


# ---------------------------------------------------------------- closing line value
def _fair_now(p, featured, props_cache):
    """Current sharp no-vig chance for this exact pick (same side, same line) from cached odds, or None."""
    if p['market'] in me.GAME_MARKETS:
        ev = next((e for e in featured if e.get('id') == p['event_id']), None)
        if not ev:
            return None
        offers = [o for o in me._offers(ev) if o['market'] == p['market']]
        if not offers:
            return None
        line = None
        if p['market'] == 'spreads':
            # stored line is the picked side's points; offers are keyed by the home line
            line = p['line'] if p['selection'] == ev.get('home_team') else -p['line']
        elif p['market'] == 'totals':
            line = p['line']
        cons = me._consensus(offers, line)  # every book's price moved to this pick's line
        if not cons:
            return None
        pa = cons['fair_a']
        side_a = p['selection'] in (ev.get('home_team'), 'Over')
        return pa if side_a else 1 - pa
    ev = props_cache.get(p['event_id'])
    if not ev:
        return None
    offers = me._prop_offers(ev).get((p['player'], p['market'], p['line']))
    if not offers:
        return None
    sharp = [o for o in offers if o['weight'] >= me.SHARP_MIN_WEIGHT] or offers
    w = sum(o['weight'] * me._liquidity_weight(o) for o in sharp)
    over = sum(o['weight'] * me._liquidity_weight(o) * o['fair'][0] for o in sharp) / w
    return over if p['selection'] == 'Over' else 1 - over


def refresh_closing():
    """Before kickoff, keep the latest sharp fair price as the 'closing' line for each open pick."""
    init()
    feat = odds_feed.featured()
    featured = feat.get('data') or [] if feat.get('ok') else []
    props_cache = {}
    now = _now()
    with store.conn() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM board_picks WHERE status='OPEN'")]
        for p in rows:
            try:
                if datetime.fromisoformat(p['commence_time'].replace('Z', '+00:00')) <= now:
                    continue  # game started: the last value seen before kickoff stays as the close
            except (TypeError, ValueError):
                continue
            if p['market'] not in me.GAME_MARKETS and p['event_id'] not in props_cache:
                pp = odds_feed.props(p['event_id'])
                props_cache[p['event_id']] = pp.get('data') if pp.get('ok') else None
            try:
                fair = _fair_now(p, featured, props_cache)
            except Exception:
                fair = None
            if fair is None:
                continue
            clv = fair - me.implied(p['price'])  # > 0: you beat the closing fair price
            c.execute("UPDATE board_picks SET close_fair_prob=?,close_seen_at=?,clv=? WHERE id=?",
                      (round(fair, 4), now.isoformat(), round(clv, 4), p['id']))


# ---------------------------------------------------------------- grading
_CACHE = {}


def _nflverse(kind):
    if kind in _CACHE and time.time() - _CACHE[kind][0] < 900:
        return _CACHE[kind][1]
    import nflreadpy as nfl
    import polars as pl
    from model_config import LIVE_SEASON
    df = nfl.load_schedules([LIVE_SEASON]) if kind == 'schedule' else nfl.load_player_stats([LIVE_SEASON], summary_level='week')
    df = df if isinstance(df, pl.DataFrame) else pl.from_pandas(df)
    rows = df.to_dicts()
    _CACHE[kind] = (time.time(), rows)
    return rows


def _norm(name):
    s = unicodedata.normalize('NFKD', str(name or '')).encode('ascii', 'ignore').decode().lower()
    s = re.sub(r'\b(jr|sr|ii|iii|iv|v)\b\.?', '', s)
    return re.sub(r'[^a-z]', '', s)


def _find_game(p, schedule):
    h, a = ABBR.get(p['home_team'], p['home_team']), ABBR.get(p['away_team'], p['away_team'])
    try:
        day = datetime.fromisoformat(p['commence_time'].replace('Z', '+00:00')) - timedelta(hours=5)
    except (TypeError, ValueError):
        return None
    for g in schedule:
        if g.get('home_team') == h and g.get('away_team') == a:
            try:
                gd = datetime.fromisoformat(str(g.get('gameday')))
            except ValueError:
                continue
            if abs((gd.date() - day.date()).days) <= 1:
                return g
    return None


def _settle(p, actual):
    """W / L / P for a number that has to beat the line."""
    sel, line = p['selection'], p['line']
    if p['market'] == 'h2h':
        return 'W' if actual > 0 else 'L' if actual < 0 else 'P'
    if p['market'] == 'spreads':
        x = actual + line
        return 'W' if x > 0 else 'L' if x < 0 else 'P'
    over = sel == 'Over'
    if actual == line:
        return 'P'
    return 'W' if (actual > line) == over else 'L'


def grade_open():
    """Grade every open pick whose game is final. Returns (graded, note)."""
    init()
    now = _now()
    with store.conn() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM board_picks WHERE status='OPEN'")]
    due = []
    for p in rows:
        try:
            if datetime.fromisoformat(p['commence_time'].replace('Z', '+00:00')) + timedelta(hours=GRADE_AFTER_HOURS) <= now:
                due.append(p)
        except (TypeError, ValueError):
            continue
    if not due:
        return 0, None
    try:
        schedule = _nflverse('schedule')
    except Exception as e:
        return 0, f'Could not load final scores right now ({str(e)[:80]}); picks stay open.'
    stats = None
    graded = 0
    for p in due:
        g = _find_game(p, schedule)
        if not g or g.get('home_score') is None:
            continue  # not final yet in nflverse
        hs, as_ = float(g['home_score']), float(g['away_score'])
        result, actual, note = None, None, None
        if p['market'] in ('h2h', 'spreads'):
            mine_home = p['selection'] == p['home_team']
            actual = (hs - as_) if mine_home else (as_ - hs)
            result = _settle(p, actual)
        elif p['market'] == 'totals':
            actual = hs + as_
            result = _settle(p, actual)
        else:
            if stats is None:
                try:
                    stats = _nflverse('stats')
                except Exception as e:
                    return graded, f'Player stats unavailable ({str(e)[:80]}); prop picks stay open.'
            week_rows = [r for r in stats if r.get('week') == g.get('week')]
            if not week_rows:
                continue  # nflverse posts weekly player stats the day after; try again later
            target = _norm(p['player'])
            r = next((r for r in week_rows if _norm(r.get('player_display_name') or r.get('player_name')) == target), None)
            if r is None:
                result, note = 'VOID', 'player did not record a stat (likely inactive)'
            else:
                mk = getattr(me, 'PROP_MARKETS', {}).get(p['market'], p['market'])
                col = next((x for x in STAT_COLS.get(mk, []) if x in r), None)
                if col is None:
                    continue
                actual = float(r.get(col) or 0)
                result = _settle(p, actual)
        dec = me.american_to_decimal(p['price'])
        units = p['units'] or 0
        profit = units * (dec - 1) if result == 'W' else -units if result == 'L' else 0.0
        flat = (dec - 1) if result == 'W' else -1.0 if result == 'L' else 0.0
        with store.conn() as c:
            c.execute("""UPDATE board_picks SET actual=?,result=?,profit_units=?,flat_profit=?,status='GRADED',graded_at=?,grade_note=?
                         WHERE id=? AND status='OPEN'""",
                      (actual, result, round(profit, 3), round(flat, 3), now.isoformat(), note, p['id']))
        graded += 1
    return graded, None


def set_result(pick_id, result):
    """Manual override from the Receipts tab (W, L, P, VOID, or OPEN to undo)."""
    init()
    if result not in ('W', 'L', 'P', 'VOID', 'OPEN'):
        return False
    with store.conn() as c:
        r = c.execute("SELECT * FROM board_picks WHERE id=?", (pick_id,)).fetchone()
        if not r:
            return False
        p = dict(r)
        if result == 'OPEN':
            c.execute("UPDATE board_picks SET result=NULL,profit_units=NULL,flat_profit=NULL,status='OPEN',graded_at=NULL,grade_note=NULL WHERE id=?", (pick_id,))
            return True
        dec = me.american_to_decimal(p['price'])
        units = p['units'] or 0
        profit = units * (dec - 1) if result == 'W' else -units if result == 'L' else 0.0
        flat = (dec - 1) if result == 'W' else -1.0 if result == 'L' else 0.0
        c.execute("UPDATE board_picks SET result=?,profit_units=?,flat_profit=?,status='GRADED',graded_at=?,grade_note=? WHERE id=?",
                  (result, round(profit, 3), round(flat, 3), _now().isoformat(), 'graded by hand', pick_id))
    return True


# ---------------------------------------------------------------- records
def _record(rows):
    g = [r for r in rows if r['status'] == 'GRADED' and r['result'] in ('W', 'L', 'P')]
    w = sum(r['result'] == 'W' for r in g); l = sum(r['result'] == 'L' for r in g); pu = sum(r['result'] == 'P' for r in g)
    flat = sum(r['flat_profit'] or 0 for r in g)
    kelly = sum(r['profit_units'] or 0 for r in g)
    risked = sum(r['units'] or 0 for r in g if r['result'] != 'P')
    clv = [r['clv'] for r in rows if r['clv'] is not None]
    return {'picks': len(rows), 'graded': len(g), 'open': sum(r['status'] == 'OPEN' for r in rows),
            'record': f'{w}-{l}' + (f'-{pu}' if pu else ''), 'wins': w, 'losses': l, 'pushes': pu,
            'win_rate': round(w / (w + l), 4) if w + l else None,
            'flat_units': round(flat, 2), 'flat_roi': round(flat / (w + l), 4) if w + l else None,
            'kelly_units': round(kelly, 2), 'kelly_roi': round(kelly / risked, 4) if risked else None,
            'avg_clv': round(sum(clv) / len(clv), 4) if clv else None,
            'beat_close': round(sum(1 for x in clv if x > 0) / len(clv), 4) if clv else None}


def summary():
    init()
    with store.conn() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM board_picks ORDER BY commence_time DESC, grade DESC, id DESC")]
    rows = _capped(rows)
    for r in rows:
        r['why'] = json.loads(r.pop('why_json') or '[]')
    by_grade = [{'grade': g, **_record([r for r in rows if r['grade'] == g])} for g in (5, 4, 3, 2, 1)]
    game = [r for r in rows if r['market'] in me.GAME_MARKETS]
    props = [r for r in rows if r['market'] not in me.GAME_MARKETS]
    return {'overall': _record(rows), 'by_grade': by_grade,
            'by_type': [{'type': 'Game lines', **_record(game)}, {'type': 'Player props', **_record(props)}],
            'picks': rows}
