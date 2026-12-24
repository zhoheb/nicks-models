"""V5.9 player-prop filters (Zach, 2026-11-30).

1. DEFENSE CHECK: every defense ranked on points allowed per game and yards allowed per game
   (total, passing, rushing). Rank 1 = the stingiest (allows the fewest).
     STINGY  = top 8 in the yards that matter for the prop (pass yds for QB/receiving props,
               rush yds for rushing props) OR top 8 in points allowed.
     ELITE   = top 8 in BOTH.
     SOFT    = bottom 8 in the yards that matter AND bottom 12 in points allowed.
   Overs against a STINGY/ELITE defense are never bet. Unders against them get a boost.
2. SITUATION CHECK: props are skipped (not projected, not bet) when the situation is new:
     - small sample: fewer than MIN_GAMES games this season with real usage
     - traded/signed: fewer than 3 games with the new team (data/roster_moves.json)
     - QB change: this week's starter did not start at least 2 of the player's last 3 games
       (WR/TE/RB on that team), or the starter has fewer than 3 starts for the team (his own props)
     - QB not confirmed: data/starting_qbs.json entry has "unsettled": true
     - role change: targets (or carries) in the last 2 games are far from the player's normal role
     - key teammate newly out: a teammate with a big target or carry share is Out this week
       after playing last game, so everyone's role on that side of the ball shifts
Uses only the nflverse weekly player stats + schedules the model already loads. No Odds API credits.
"""
import time
from datetime import date

MIN_GAMES = 4          # games this season with usage before a player's props count
STINGY_RANK = 8        # top 8 defenses = stingy
SOFT_RANK = 25         # 25th-32nd in yards allowed = soft
SOFT_PTS_RANK = 21     # and 21st-32nd in points allowed
_cache = {}

RUSH_MARKETS = {"rushing_yards", "rushing_attempts", "rushing_tds"}


def _norm(n):
    try:
        import news_injuries as ni
        return ni.norm(n)
    except Exception:
        return str(n or "").lower().strip()


def _ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _f(x):
    try:
        return float(x) if x is not None else 0.0
    except (TypeError, ValueError):
        return 0.0


# ---------------------------------------------------------------- defense rankings
def _points_allowed(season):
    """{team: [points allowed per game]} from nflverse schedules (finished regular-season games)."""
    out = {}
    try:
        import nflreadpy as nfl
        import polars as pl
        s = nfl.load_schedules([season])
        s = s if isinstance(s, pl.DataFrame) else pl.from_pandas(s)
        for r in s.filter(pl.col("game_type") == "REG").iter_rows(named=True):
            if r.get("home_score") is None or r.get("away_score") is None:
                continue
            out.setdefault(r["home_team"], []).append(_f(r["away_score"]))
            out.setdefault(r["away_team"], []).append(_f(r["home_score"]))
    except Exception:
        pass
    return out


def defense_table(df, season):
    """Per-defense points/yards allowed per game and ranks (1 = allows the fewest). Cached 30 min."""
    key = ("def", season, df.height if df is not None else 0)
    if key in _cache and time.time() - _cache[key][0] < 1800:
        return _cache[key][1]
    import polars as pl
    cur = df.filter(pl.col("season") == season)
    games = {}  # (defense, week) -> {pass, rush}
    for r in cur.select([c for c in ("opponent_team", "week", "position", "passing_yards", "rushing_yards")
                         if c in cur.columns]).iter_rows(named=True):
        d = r.get("opponent_team")
        if not d:
            continue
        g = games.setdefault((d, r["week"]), {"pass": 0.0, "rush": 0.0})
        g["pass"] += _f(r.get("passing_yards"))
        g["rush"] += _f(r.get("rushing_yards"))
    pts = _points_allowed(season)
    teams = {}
    for (d, wk), g in games.items():
        t = teams.setdefault(d, {"pass": [], "rush": []})
        t["pass"].append(g["pass"]); t["rush"].append(g["rush"])
    table = {}
    for d, t in teams.items():
        n = len(t["pass"])
        p = pts.get(d) or []
        table[d] = {"team": d, "games": n,
                    "pass_yds": round(sum(t["pass"]) / n, 1), "rush_yds": round(sum(t["rush"]) / n, 1),
                    "total_yds": round((sum(t["pass"]) + sum(t["rush"])) / n, 1),
                    "points": round(sum(p) / len(p), 1) if p else None}
    for stat in ("pass_yds", "rush_yds", "total_yds", "points"):
        vals = {d: v[stat] for d, v in table.items() if v[stat] is not None}
        for d in table:
            v = table[d][stat]
            table[d][stat + "_rank"] = None if v is None else 1 + sum(1 for x in vals.values() if x < v)
    lg = [v["points"] for v in table.values() if v["points"] is not None]
    league = {"points": sum(lg) / len(lg) if lg else 22.5}
    _cache[key] = (time.time(), (table, league))
    return table, league


def defense_check(opp, market, df, season):
    """{tier, note, points_mult, ...} for a prop against this defense. tier: ELITE / STINGY / SOFT / AVERAGE."""
    try:
        table, league = defense_table(df, season)
    except Exception:
        return {"tier": "UNKNOWN", "note": None, "points_mult": 1.0}
    d = table.get(opp)
    if not d or d["games"] < 3:
        return {"tier": "UNKNOWN", "note": None, "points_mult": 1.0}
    rush = market in RUSH_MARKETS
    ystat = "rush_yds" if rush else "pass_yds"
    yr, pr = d[ystat + "_rank"], d.get("points_rank")
    ylab = "rush yds" if rush else "pass yds"
    tough_y = yr is not None and yr <= STINGY_RANK
    tough_p = pr is not None and pr <= STINGY_RANK
    if tough_y and tough_p:
        tier = "ELITE"
    elif tough_y or tough_p:
        tier = "STINGY"
    elif yr is not None and yr >= SOFT_RANK and pr is not None and pr >= SOFT_PTS_RANK:
        tier = "SOFT"
    else:
        tier = "AVERAGE"
    # Points allowed also moves the projection a little (fewer points = fewer drives into scoring range).
    pm = 1.0
    if d.get("points") and league["points"]:
        w = d["games"] / (d["games"] + 6)
        strength = 1.0 if market in ("receiving_tds", "rushing_tds", "passing_tds") else 0.5
        pm = max(.85, min(1.15, 1 + strength * w * (d["points"] / league["points"] - 1)))
    note = (f"{opp} D {tier.lower()}: {_ordinal(yr)} fewest {ylab} ({d[ystat]:.0f}/g), "
            f"{_ordinal(pr) if pr else '?'} fewest points ({d['points'] if d['points'] is not None else '?'}/g)")
    return {"tier": tier, "note": note, "points_mult": round(pm, 3), "yds_rank": yr, "points_rank": pr,
            "yds_allowed": d[ystat], "points_allowed": d["points"]}


# ---------------------------------------------------------------- situation checks
def _starters(cur):
    """{(team, week): QB name with the most pass attempts} for the current season."""
    best = {}
    for r in cur.iter_rows(named=True):
        if str(r.get("position") or "").upper() != "QB":
            continue
        a = _f(r.get("attempts") if "attempts" in r else r.get("passing_attempts"))
        k = (r.get("team"), r.get("week"))
        if a > 0 and (k not in best or a > best[k][0]):
            best[k] = (a, r.get("player_display_name") or r.get("player_name"))
    return {k: v[1] for k, v in best.items()}


def context(df, season):
    """Everything the per-player check needs, built once per projections() call."""
    import polars as pl
    cur = df.filter(pl.col("season") == season)
    starters = _starters(cur)
    team_weeks = {}
    for (t, w) in starters:
        team_weeks.setdefault(t, []).append(w)
    last_qb = {t: starters[(t, max(ws))] for t, ws in team_weeks.items()}
    try:
        import context_overlay
        named = context_overlay.starting_qbs()
    except Exception:
        named = {}
    this_week = dict(last_qb)
    unsettled = {}
    for t, v in named.items():
        this_week[t] = v.get("starter") or this_week.get(t)
        if v.get("unsettled"):
            unsettled[t] = v.get("note") or f"{v.get('starter')} or {v.get('replaces')}"
    # usage shares per player per week (for the key-teammate-out check)
    share = {}
    for r in cur.iter_rows(named=True):
        t, w = r.get("team"), r.get("week")
        share.setdefault((t, w), []).append(r)
    last_week = {t: max(ws) for t, ws in team_weeks.items()}
    return {"starters": starters, "this_week": this_week, "unsettled": unsettled,
            "last_week": last_week, "rows_by_team_week": share}


def _status_out(name, team):
    try:
        import prop_model
        s = str(prop_model._injury_status(name, team) or "").lower()
        return any(k in s for k in ("out", "injured reserve", "ir", "pup", "nfi", "suspend", "doubtful"))
    except Exception:
        return False


def _key_teammates_out(ctx, team, name):
    """Teammates who carried a big share last game and are Out this week -> roles shift for everyone."""
    wk = ctx["last_week"].get(team)
    if wk is None:
        return []
    key = ("k", team, wk)
    if key not in _cache or time.time() - _cache[key][0] > 900:
        rows = ctx["rows_by_team_week"].get((team, wk), [])
        tot_car = sum(_f(r.get("carries")) for r in rows if str(r.get("position") or "").upper() != "QB") or 1
        outs = []
        for r in rows:
            pos = str(r.get("position") or "").upper()
            nm = r.get("player_display_name") or r.get("player_name")
            ts = _f(r.get("target_share"))
            cs = _f(r.get("carries")) / tot_car if pos in ("RB", "FB") else 0
            big = (pos in ("WR", "TE", "RB") and ts >= .20) or cs >= .50
            if big and _status_out(nm, team):
                outs.append((nm, pos, "pass" if ts >= .20 else "rush"))
        _cache[key] = (time.time(), outs)
    return [o for o in _cache[key][1] if _norm(o[0]) != _norm(name)]


def situation_check(name, team, pos, market, hist, ctx, season, moved=False):
    """None if the player's situation is stable, else a short reason to skip his props."""
    import polars as pl
    pos = str(pos or "").upper()
    cur = hist.filter(pl.col("season") == season)
    if "team" in cur.columns:
        with_team = cur.filter(pl.col("team") == team)
    else:
        with_team = cur
    rows = list(with_team.iter_rows(named=True))
    rush = market in RUSH_MARKETS
    passing = market.startswith("passing")

    def used(r):
        if pos == "QB":
            return _f(r.get("attempts")) >= 10 or (rush and _f(r.get("carries")) >= 3)
        if rush:
            return _f(r.get("carries")) >= 1
        return _f(r.get("targets")) >= 1

    games = [r for r in rows if used(r)]
    if moved and len(rows) < 3:
        return f"new team: only {len(rows)} game(s) with {team} since the move"
    if len(games) < MIN_GAMES:
        return f"small sample: {len(games)} game(s) this season with {team}"

    # QB not confirmed yet
    if team in ctx["unsettled"] and (passing or pos in ("WR", "TE") or (pos == "RB" and not rush)):
        return f"{team} starting QB not confirmed yet ({ctx['unsettled'][team]})"

    qb = ctx["this_week"].get(team)
    if qb:
        qbn = _norm(qb)
        if pos == "QB":
            if _norm(name) != qbn:
                return f"not this week's starter ({qb} starts for {team})"
            starts = sum(1 for (t, w), s in ctx["starters"].items() if t == team and _norm(s) == qbn)
            if starts < 3:
                return f"new starter: only {starts} start(s) for {team} this season"
        else:
            weeks = sorted(r["week"] for r in rows)[-3:]
            with_qb = sum(1 for w in weeks if _norm(ctx["starters"].get((team, w), "")) == qbn)
            if len(weeks) >= 2 and with_qb < 2:
                return f"QB change: {qb} started only {with_qb} of his last {len(weeks)} games"

    # role change: last 2 games vs his earlier games this season
    stat = "carries" if (rush and pos != "QB") else ("targets" if pos != "QB" else None)
    if stat and len(games) >= MIN_GAMES + 1:
        recent = [_f(r.get(stat)) for r in rows[-2:]]
        before = [_f(r.get(stat)) for r in rows[:-2]]
        if before:
            rb, bb = sum(recent) / len(recent), sum(before) / len(before)
            gap = 3 if stat == "targets" else 5
            if bb > 0 and abs(rb - bb) >= gap and not (.55 <= rb / bb <= 1.7):
                return f"role change: {rb:.1f} {stat}/g last 2 games vs {bb:.1f} before"

    outs = _key_teammates_out(ctx, team, name)
    for nm, opos, kind in outs:
        if pos == "QB":
            continue  # QB volume does not move much when one weapon is out
        if (kind == "pass" and not rush) or (kind == "rush" and rush and pos in ("RB", "FB")):
            return f"role shifting: {nm} ({opos}) is out this week"
    return None


# ---------------------------------------------------------------- report for the dashboard
_LAST = {"skipped": [], "at": None}


def remember(skipped):
    _LAST["skipped"] = skipped
    _LAST["at"] = date.today().isoformat()


def report(df=None, season=None):
    table = {}
    if df is not None:
        try:
            table, _ = defense_table(df, season)
        except Exception:
            table = {}
    rows = sorted(table.values(), key=lambda r: (r.get("points_rank") or 99))
    for r in rows:
        tp, tpass, trush = r.get("points_rank"), r.get("pass_yds_rank"), r.get("rush_yds_rank")
        r["vs_pass"] = ("ELITE" if tp and tp <= STINGY_RANK and tpass <= STINGY_RANK else
                        "STINGY" if (tp and tp <= STINGY_RANK) or tpass <= STINGY_RANK else
                        "SOFT" if tpass >= SOFT_RANK and tp and tp >= SOFT_PTS_RANK else "AVERAGE")
        r["vs_run"] = ("ELITE" if tp and tp <= STINGY_RANK and trush <= STINGY_RANK else
                       "STINGY" if (tp and tp <= STINGY_RANK) or trush <= STINGY_RANK else
                       "SOFT" if trush >= SOFT_RANK and tp and tp >= SOFT_PTS_RANK else "AVERAGE")
    seen, skipped = set(), []
    for s in _LAST["skipped"]:
        k = (s["player"], s["reason"])
        if k not in seen:
            seen.add(k); skipped.append(s)
    return {"defenses": rows, "skipped": skipped,
            "rules": {"min_games": MIN_GAMES, "stingy_rank": STINGY_RANK, "soft_rank": SOFT_RANK,
                      "soft_points_rank": SOFT_PTS_RANK}}
