"""V6.1 player-prop ROLE filter + role/environment features (Zach, 2026-12-09).

Zach: focus props on players with a high snap count (real starters) and stay away from backups,
part-time players, and guys who are only playing because the starter in front of them is hurt.

1. STARTER CHECK (nflverse/PFR snap counts, free):
     WR needs 65%+ of offensive snaps, TE 60%+, RB 45%+, QB 80%+
     - on average over his last 3 games, AND in at least 2 of those 3 games.
     - RB rushing props also need 40%+ of the team's RB carries over the last 3 games (no committee backs).
2. FILL-IN CHECK: if he only became a starter recently, and a teammate at his position who was the
   starter before is the reason (that teammate stopped playing), then:
     - that teammate could be back this week (not listed Out/IR/Doubtful)  -> skip
     - he has fewer than FILLIN_MIN_GAMES games in the bigger role          -> skip
     - otherwise he is kept but tagged FILL-IN (established).
3. NORMAL-ROLE GAMES: his projection only uses games where he played his normal role
   (snap share at least 75% of his last-3 average), so games he left hurt, blowouts where he sat,
   and games from before he was promoted no longer drag the average.
4. ENVIRONMENT: team pace (plays/game), opponent pressure rate (sacks + QB hits per dropback), and a
   kickoff wind/rain forecast for outdoor games (Open-Meteo, free, no key). The trained model
   (prop_sim.py) already sees pace and pressure, so env_multiplier() splits them from the weather.
No Odds API credits are used.
"""
import json
import math
import time
import urllib.request
from datetime import datetime, timezone

SNAP_MIN = {"WR": .65, "TE": .60, "RB": .45, "FB": 1.01, "QB": .80}
RB_CARRY_SHARE_MIN = .40
NORMAL_FRAC = .75
FILLIN_MIN_GAMES = 4
_cache = {}

# Home stadium coordinates (outdoor and retractable). Domes listed with None (never weather).
STADIUMS = {
    "ARI": None, "ATL": None, "BAL": (39.278, -76.623), "BUF": (42.774, -78.787), "CAR": (35.226, -80.853),
    "CHI": (41.862, -87.617), "CIN": (39.095, -84.516), "CLE": (41.506, -81.700), "DAL": None,
    "DEN": (39.744, -105.020), "DET": None, "GB": (44.501, -88.062), "HOU": None, "IND": None,
    "JAX": (30.324, -81.637), "KC": (39.049, -94.484), "LA": None, "LAC": None, "LV": None,
    "MIA": (25.958, -80.239), "MIN": None, "NE": (42.091, -71.264), "NO": None, "NYG": (40.814, -74.074),
    "NYJ": (40.814, -74.074), "PHI": (39.901, -75.168), "PIT": (40.447, -80.016), "SEA": (47.595, -122.332),
    "SF": (37.403, -121.970), "TB": (27.976, -82.503), "TEN": (36.166, -86.771), "WAS": (38.908, -76.864),
}


def _norm(n):
    try:
        import news_injuries as ni
        return ni.norm(n)
    except Exception:
        return str(n or "").lower().strip()


def _f(x):
    try:
        return float(x) if x is not None and not (isinstance(x, float) and math.isnan(x)) else 0.0
    except (TypeError, ValueError):
        return 0.0


def _timed(key, ttl, fn):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    try:
        val = fn()
    except Exception:
        val = hit[1] if hit else None
    _cache[key] = (time.time(), val)
    return val


# ------------------------------------------------------------------ data
def snaps(seasons):
    """{(season, team, week): {"plays": team offensive plays, "players": {norm name: (pct, position)}}}."""
    def load():
        import nflreadpy as nfl
        import polars as pl
        s = nfl.load_snap_counts(list(seasons))
        s = s if isinstance(s, pl.DataFrame) else pl.from_pandas(s)
        out = {}
        for r in s.filter(pl.col("game_type") == "REG").select(
                ["season", "team", "week", "player", "position", "offense_snaps", "offense_pct"]).iter_rows(named=True):
            k = (r["season"], r["team"], r["week"])
            g = out.setdefault(k, {"plays": 0.0, "players": {}})
            pct, n = _f(r["offense_pct"]), _f(r["offense_snaps"])
            if pct > 0:
                g["plays"] = max(g["plays"], n)   # the QB/linemen play every snap
                g["players"][_norm(r["player"])] = (pct, str(r["position"] or "").upper())
        return out
    return _timed(("snaps", tuple(seasons)), 3600, load) or {}


def schedules(seasons):
    def load():
        import nflreadpy as nfl
        import polars as pl
        s = nfl.load_schedules(list(seasons))
        s = s if isinstance(s, pl.DataFrame) else pl.from_pandas(s)
        return s.filter(pl.col("game_type") == "REG").to_dicts()
    return _timed(("sched", tuple(seasons)), 3600, load) or []


# ------------------------------------------------------------------ per-player role
def _short(k):
    parts = k.split()
    return (parts[0][:1], parts[-1]) if parts else ("", "")


def player_snaps(name, team, season, snapmap):
    """[(week, pct)] for every game his team played this season (0.0 when he didn't play), oldest first."""
    k = _norm(name)
    weeks = sorted(w for (s, t, w) in snapmap if s == season and t == team)
    if weeks and not any(k in snapmap[(season, team, w)]["players"] for w in weeks):
        # name spelled differently on the snap sheet (Kenny/Kenneth): same first initial + last name
        sk = _short(k)
        for w in weeks:
            alt = next((x for x in snapmap[(season, team, w)]["players"] if _short(x) == sk), None)
            if alt:
                k = alt
                break
    return [(w, snapmap[(season, team, w)]["players"].get(k, (0.0, ""))[0]) for w in weeks]


def _carry_share(hist_rows, team_rows_by_week, weeks):
    tot = mine = 0.0
    for w in weeks:
        rows = team_rows_by_week.get(w, [])
        tot += sum(_f(r.get("carries")) for r in rows if str(r.get("position") or "").upper() in ("RB", "FB"))
        mine += sum(_f(r.get("carries")) for r in hist_rows if r.get("week") == w)
    return mine / tot if tot else None


def _status(name, team):
    try:
        import prop_model
        return str(prop_model._injury_status(name, team) or "")
    except Exception:
        return ""


def _is_out(status):
    s = status.lower()
    return any(k in s for k in ("out", "injured reserve", "ir", "pup", "nfi", "suspend", "doubtful"))


def check(name, team, pos, market, hist, season, ctx):
    """Role verdict for one player: {"ok", "reason", "role", "snap_l3", "normal_weeks", ...}."""
    import polars as pl
    pos = str(pos or "").upper()
    snapmap = ctx["snaps"]
    series = player_snaps(name, team, season, snapmap)
    need = SNAP_MIN.get(pos, .60)
    out = {"ok": True, "reason": None, "role": "STARTER", "snap_need": need}
    if not series or not any(p > 0 for _, p in series):
        out.update(ok=False, reason="no snap counts found for him this season", role="UNKNOWN")
        return out
    active = [(w, p) for w, p in series if p > 0]
    last3 = active[-3:]
    l3 = sum(p for _, p in last3) / len(last3)
    hits = sum(1 for _, p in last3 if p >= need)
    out.update(snap_l3=round(l3, 3), snap_season=round(sum(p for _, p in active) / len(active), 3),
               starter_games=sum(1 for _, p in active if p >= need))
    # normal-role games: within 75% of his current (last-3) snap share
    out["normal_weeks"] = {w for w, p in active if p >= NORMAL_FRAC * l3}
    if (l3 < need and pos != "QB") or hits < 2:
        out.update(ok=False, role="BACKUP / PART-TIME",
                   reason=f"not a full-time starter: {l3:.0%} of snaps last 3 games, {hits} of 3 at {need:.0%}+ (needs {need:.0%})")
        return out

    rows = list(hist.filter((pl.col("season") == season) & (pl.col("team") == team)).iter_rows(named=True)) \
        if "team" in hist.columns else []
    if pos in ("RB", "FB") and market.startswith("rushing"):
        cs = _carry_share(rows, ctx["team_rows"].get(team, {}), [w for w, _ in last3])
        out["carry_share_l3"] = None if cs is None else round(cs, 3)
        if cs is not None and cs < RB_CARRY_SHARE_MIN:
            out.update(ok=False, role="COMMITTEE BACK",
                       reason=f"committee back: {cs:.0%} of his team's RB carries last 3 games (needs {RB_CARRY_SHARE_MIN:.0%})")
            return out

    # fill-in check: the current run of starter games, and what he was before it
    run = []
    for w, p in reversed(series):
        if p >= need:
            run.append(w)
        elif p > 0 or run:
            break
    run = sorted(run)
    before = [(w, p) for w, p in series if w < (run[0] if run else 99)]
    was_backup = sum(1 for _, p in before if 0 < p < need) >= 2
    if pos != "QB" and run and was_backup:
        me = _norm(name)
        stat = "carries" if pos in ("RB", "FB") else "targets"
        trows = ctx["team_rows"].get(team, {})

        def per_game(k, weeks):
            v = [sum(_f(r.get(stat)) for r in trows.get(w, []) if _norm(r.get("player_display_name")) == k) for w in weeks]
            return sum(v) / len(v) if v else 0.0
        my_pre = per_game(me, [w for w, p in before if p > 0])
        for other, games in ctx["regulars"].get((team, pos), {}).items():
            if other == me:
                continue
            played = ctx["played"].get((team, other), set())
            pre = [w for w in games if w < run[0]]
            missed = [w for w in run if w not in played]          # he didn't play at all (not just fewer snaps)
            if len(pre) < 3 or len(missed) < max(1, len(run) - 1):
                continue
            if per_game(other, pre) <= my_pre + (1.0 if stat == "targets" else 2.0):
                continue                                          # he wasn't the bigger part of the offense
            nm = ctx["names"].get(other, other.title())
            st = _status(nm, team)
            back_soon = bool(st) and not _is_out(st)              # listed Questionable/Probable = could return
            if back_soon:
                out.update(ok=False, role="FILL-IN",
                           reason=f"fill-in: {nm} ({pos}) is listed {st} and could be back; "
                                  f"this player's bigger role started only {len(run)} game(s) ago")
                return out
            if len(run) < FILLIN_MIN_GAMES:
                out.update(ok=False, role="FILL-IN",
                           reason=f"fill-in: playing because {nm} ({pos}) is {st or 'not playing'}; only {len(run)} game(s) in the bigger role")
                return out
            out["role"] = f"FILL-IN for {nm} ({len(run)} games, kept)"
            break
    return out


def context(df, season):
    """Built once per projections() call: snap counts, regular starters per team/position, team rows by week."""
    import polars as pl
    snapmap = snaps([season - 1, season])
    regulars, names, played = {}, {}, {}
    for (s, t, w), g in snapmap.items():
        if s != season:
            continue
        for k, (p, pos) in g["players"].items():
            played.setdefault((t, k), set()).add(w)
            if p >= SNAP_MIN.get(pos, 2):
                regulars.setdefault((t, pos), {}).setdefault(k, set()).add(w)
    cur = df.filter(pl.col("season") == season)
    team_rows = {}
    for r in cur.select([c for c in ("team", "week", "position", "carries", "targets", "player_display_name")
                         if c in cur.columns]).iter_rows(named=True):
        team_rows.setdefault(r["team"], {}).setdefault(r["week"], []).append(r)
        if r.get("player_display_name"):
            names[_norm(r["player_display_name"])] = r["player_display_name"]
    return {"snaps": snapmap, "regulars": regulars, "played": played, "names": names, "team_rows": team_rows,
            "season": season}


# ------------------------------------------------------------------ environment
def team_env(df, season):
    """{team: {"plays": offensive plays/g, "pressure": sacks+hits per dropback, "pressure_rank": 1 = most}}."""
    def build():
        import polars as pl
        snapmap = snaps([season - 1, season])
        plays = {}
        for (s, t, w), g in snapmap.items():
            if s == season and g["plays"]:
                plays.setdefault(t, []).append(g["plays"])
        cur = df.filter(pl.col("season") == season)
        heat, drop = {}, {}
        for r in cur.iter_rows(named=True):
            t = r.get("team")
            heat[t] = heat.get(t, 0) + _f(r.get("def_sacks")) + _f(r.get("def_qb_hits"))
            if str(r.get("position") or "").upper() == "QB":
                d = r.get("opponent_team")
                drop[d] = drop.get(d, 0) + _f(r.get("attempts")) + _f(r.get("sacks_suffered"))
        out = {}
        for t, ps in plays.items():
            out[t] = {"plays": round(sum(ps) / len(ps), 1),
                      "pressure": round(heat.get(t, 0) / drop[t], 3) if drop.get(t) else None}
        lg = [v["plays"] for v in out.values()]
        avg = sum(lg) / len(lg) if lg else 63.0
        pr = sorted((v["pressure"] for v in out.values() if v["pressure"] is not None), reverse=True)
        for t, v in out.items():
            v["plays_vs_avg"] = round(v["plays"] / avg, 3)
            v["pressure_rank"] = None if v["pressure"] is None else 1 + pr.index(v["pressure"])
        return out
    return _timed(("env", season, df.height), 1800, build) or {}


def _next_game(team, season):
    now = datetime.now(timezone.utc).date().isoformat()
    games = [g for g in schedules([season]) if team in (g["home_team"], g["away_team"]) and g.get("home_score") is None
             and str(g.get("gameday") or "") >= now]
    return min(games, key=lambda g: g["gameday"]) if games else None


def weather(team, season):
    """Kickoff forecast for the team's next game: {"wind_mph", "rain_mm", "temp_f", "outdoor"}, or None."""
    g = _next_game(team, season)
    if not g:
        return None
    roof = str(g.get("roof") or "").lower()
    loc = STADIUMS.get(g["home_team"])
    if roof in ("dome", "closed") or loc is None or str(g.get("location") or "") == "Neutral":
        return {"outdoor": False, "roof": roof or "dome", "game": g}
    try:
        kick = datetime.fromisoformat(f"{g['gameday']}T{(g.get('gametime') or '13:00')}:00")
    except ValueError:
        return {"outdoor": True, "roof": roof, "game": g}

    def fetch():
        url = (f"https://api.open-meteo.com/v1/forecast?latitude={loc[0]}&longitude={loc[1]}"
               f"&hourly=wind_speed_10m,precipitation,temperature_2m&wind_speed_unit=mph&temperature_unit=fahrenheit"
               f"&timezone=America%2FNew_York&start_date={g['gameday']}&end_date={g['gameday']}")
        req = urllib.request.Request(url, headers={"User-Agent": "nfl-edge-local"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read())
    data = _timed(("wx", g["home_team"], g["gameday"]), 3 * 3600, fetch)
    out = {"outdoor": True, "roof": roof or "outdoors", "game": g}
    try:
        h = data["hourly"]
        idx = [i for i, t in enumerate(h["time"]) if kick.hour <= int(t[11:13]) <= kick.hour + 3]
        out.update(wind_mph=round(sum(h["wind_speed_10m"][i] for i in idx) / len(idx), 1),
                   rain_mm=round(sum(h["precipitation"][i] for i in idx), 1),
                   temp_f=round(sum(h["temperature_2m"][i] for i in idx) / len(idx)))
    except Exception:
        pass
    return out


def env_multiplier(team, opp, market, pos, df, season):
    """{"matchup": pace x pressure nudge, "weather": forecast nudge, "notes": [...], "wx": {...}}. Capped .85..1.06."""
    notes, m = [], 1.0
    env = team_env(df, season)
    me, them = env.get(team) or {}, env.get(opp) or {}
    passing = market.startswith("passing") or market in ("receiving_yards", "receptions", "targets")
    if me.get("plays_vs_avg"):
        pace = max(.97, min(1.03, 1 + .5 * (me["plays_vs_avg"] - 1)))
        if abs(pace - 1) >= .01:
            m *= pace
            notes.append(f"{team} runs {me['plays']:.0f} plays/g (pace x{pace:.2f})")
    if passing and them.get("pressure_rank"):
        r = them["pressure_rank"]
        if r <= 6:
            k = .97 if market in ("receiving_yards", "passing_yards") else .985
            m *= k
            notes.append(f"{opp} pass rush #{r} in pressure rate (x{k})")
        elif r >= 27:
            m *= 1.02
            notes.append(f"{opp} pass rush #{r} of 32 in pressure rate (x1.02)")
    k = 1.0
    try:
        wx = weather(team, season)
    except Exception:
        wx = None
    if wx and wx.get("outdoor") and wx.get("wind_mph") is not None:
        wind, rain = wx["wind_mph"], wx.get("rain_mm") or 0
        if passing:
            k *= .88 if wind >= 20 else .94 if wind >= 15 else 1.0
            k *= .96 if rain >= 2.5 else 1.0
        elif market.startswith("rushing") and pos != "QB":
            k *= 1.03 if wind >= 15 or rain >= 2.5 else 1.0
        if k != 1.0 or wind >= 12:
            notes.append(f"Forecast {wind:.0f} mph wind, {rain:.1f} mm rain at kickoff (x{k:.2f})")
    return {"matchup": max(.9, min(1.05, m)), "weather": max(.85, min(1.05, k)), "notes": notes,
            "wx": {kk: v for kk, v in (wx or {}).items() if kk != "game"}}
