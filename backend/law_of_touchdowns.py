"""The Law of Touchdowns (V4.9).

For every game on the upcoming slate:
  1. Rank all 32 defenses (per game) on the red-zone and touchdown volume they ALLOW by position
     (RZ targets to WR/TE/RB, RZ carries to RB/QB, TDs by position, receiving/rushing YPG).
  2. Find the opposing players whose red-zone role lines up with those weaknesses ("matchup winners").
  3. Estimate each player's anytime-TD probability from red-zone usage, then adjust it for
     the defense's position-specific leaks, the defense's scheme (man vs zone, blitz rate, box count)
     against how the player's own role changes under that scheme, and the projected team total.

Data: nflverse play-by-play + rosters, plus nflverse participation charting (coverage type, pass
rushers, box count) when it is published for the season. If charting is missing, the optional
user-supplied data/coverage_team_rates.csv + data/coverage_player_splits.csv are used instead.
Nothing is invented: a missing input means a neutral 1.00 factor and a visible note.
Sportsbook prices are read only from the existing disk cache; this module never spends Odds API credits.
"""
import game_script
import glob, json, math, re, time
from pathlib import Path
import polars as pl
import nflreadpy as nfl
from model_config import LIVE_SEASON

ROOT = Path(__file__).resolve().parent.parent
ODDS_CACHE = ROOT / "data" / "odds_cache"
TTL = 1800
_cache = {}

POSITIONS = ("QB", "RB", "WR", "TE")
# (stat, position, label shown on the board). Rank 1 = the defense that allows the MOST per game.
CATEGORIES = [
    ("rz_targets", "WR", "RZ WR targets"), ("rz_targets", "TE", "RZ TE targets"), ("rz_targets", "RB", "RZ RB targets"),
    ("rz_carries", "RB", "RZ RB carries"), ("rz_carries", "QB", "RZ QB carries"),
    ("tds", "WR", "WR TDs"), ("tds", "TE", "TE TDs"), ("tds", "RB", "RB TDs"), ("tds", "QB", "QB TDs (rush/rec)"),
    ("rush_tds", "RB", "RB rushing TDs"), ("rec_tds", "RB", "RB receiving TDs"),
    ("rec_yds", "WR", "WR receiving YPG"), ("rec_yds", "TE", "TE receiving YPG"), ("rec_yds", "RB", "RB receiving YPG"),
    ("rush_yds", "RB", "RB rushing YPG"), ("rush_yds", "QB", "QB rushing YPG"),
]
# Which defensive leaks feed which TD type for a position.
REC_LEAKS = ("rz_targets", "rec_tds")
RUSH_LEAKS = ("rz_carries", "rush_tds")
SHOW_RANK = 12          # a defense "leak" is shown on the board when it ranks this high or higher
PRIOR_WEIGHT = 0.35     # weight on last season's charting when estimating a defense's scheme
LEAGUE_TEAM_POINTS = 22.5


# ---------------------------------------------------------------- helpers
def _ordinal(n):
    if n == 1: return "most"
    suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf} most"

def _norm(name):
    s = re.sub(r"[^a-z ]", "", str(name or "").lower().replace("-", " "))
    return " ".join(w for w in s.split() if w not in ("jr", "sr", "ii", "iii", "iv", "v"))

def _short(name):
    parts = str(name or "").split()
    return f"{parts[0][0]}. {' '.join(parts[1:])}" if len(parts) > 1 else str(name or "")

def _cap(x, lo, hi): return max(lo, min(hi, x))

def _f(x, default=0.0):
    try:
        return default if x is None else float(x)
    except (TypeError, ValueError):
        return default

def _american_to_prob(o):
    o = _f(o, None)
    if o is None or o == 0: return None
    return 100 / (o + 100) if o > 0 else -o / (-o + 100)

def _fair_american(p):
    if p is None or p <= 0 or p >= 1: return None
    return round(-100 * p / (1 - p)) if p >= .5 else round(100 * (1 - p) / p)

def _load(fn_name, season, **kw):
    fn = getattr(nfl, fn_name, None)
    if fn is None: return None, f"nflreadpy has no {fn_name}()"
    try:
        df = fn([season], **kw)
        df = df if isinstance(df, pl.DataFrame) else pl.from_pandas(df)
        return (df, None) if not df.is_empty() else (None, f"{fn_name}({season}) returned no rows")
    except Exception as e:
        return None, f"{fn_name}({season}) unavailable: {str(e)[:120]}"


# ---------------------------------------------------------------- data loading
def _plays(season):
    df, err = _load("load_pbp", season)
    if df is None: return [], err
    want = ["game_id", "play_id", "season", "week", "season_type", "posteam", "defteam", "yardline_100", "play_type",
            "receiver_player_id", "receiver_player_name", "rusher_player_id", "rusher_player_name", "passer_player_id",
            "td_player_id", "td_team", "touchdown", "receiving_yards", "rushing_yards", "two_point_attempt",
            "qb_kneel", "qb_spike", "qb_dropback", "qb_scramble"]
    df = df.select([c for c in want if c in df.columns])
    if "season_type" in df.columns: df = df.filter(pl.col("season_type") == "REG")
    df = df.filter(pl.col("play_type").is_in(["pass", "run"]) & pl.col("posteam").is_not_null() & pl.col("defteam").is_not_null())
    for c in ("two_point_attempt", "qb_kneel", "qb_spike"):
        if c in df.columns: df = df.filter(pl.col(c).fill_null(0) != 1)
    return df.to_dicts(), None

def _positions(seasons):
    pos, names = {}, {}
    for s in seasons:
        df, _ = _load("load_rosters", s)
        if df is None: continue
        idc = next((c for c in ("gsis_id", "player_id") if c in df.columns), None)
        namec = next((c for c in ("full_name", "player_name", "football_name") if c in df.columns), None)
        if not idc or "position" not in df.columns: continue
        for r in df.select([c for c in (idc, "position", namec) if c]).to_dicts():
            if not r.get(idc): continue
            p = str(r.get("position") or "").upper()
            pos[r[idc]] = "RB" if p in ("FB", "HB") else p
            if namec and r.get(namec): names[r[idc]] = r[namec]
    if not pos:  # fallback: weekly player stats carry position too
        for s in seasons:
            df, _ = _load("load_player_stats", s, summary_level="week")
            if df is None or "player_id" not in df.columns: continue
            namec = next((c for c in ("player_display_name", "player_name") if c in df.columns), None)
            posc = next((c for c in ("position", "position_group") if c in df.columns), None)
            if not posc: continue
            for r in df.select([c for c in ("player_id", posc, namec) if c]).unique().to_dicts():
                p = str(r.get(posc) or "").upper()
                pos[r["player_id"]] = "RB" if p in ("FB", "HB") else p
                if namec and r.get(namec): names[r["player_id"]] = r[namec]
    return pos, names

def _charting(season):
    """Per-play scheme labels: man/zone, pass rushers, box count. {(game_id, play_id): {...}}"""
    df, err = _load("load_participation", season)
    if df is None: return {}, err
    gid = next((c for c in ("nflverse_game_id", "game_id") if c in df.columns), None)
    if not gid or "play_id" not in df.columns: return {}, "participation file has no game/play ids"
    cols = [c for c in ("defense_man_zone_type", "defense_coverage_type", "number_of_pass_rushers", "defenders_in_box") if c in df.columns]
    if not cols: return {}, "participation file has no coverage/box columns"
    out = {}
    for r in df.select([gid, "play_id"] + cols).to_dicts():
        mz = str(r.get("defense_man_zone_type") or "").upper()
        cov = "man" if "MAN" in mz else "zone" if "ZONE" in mz else None
        rush = r.get("number_of_pass_rushers")
        shell = str(r.get("defense_coverage_type") or "").upper().replace("_", " ").strip() or None
        out[(r[gid], int(_f(r["play_id"])))] = {"cov": cov, "shell": shell, "blitz": None if rush is None else _f(rush) >= 5,
                                                 "box": None if r.get("defenders_in_box") is None else _f(r["defenders_in_box"])}
    labelled = sum(1 for v in out.values() if v["cov"])
    if not labelled: return out, f"participation({season}) has no man/zone labels"
    return out, None


def _slate():
    df, err = _load("load_schedules", LIVE_SEASON)
    if df is None: return [], None, err
    if "home_score" in df.columns: df = df.filter(pl.col("home_score").is_null())
    if "game_type" in df.columns: df = df.filter(pl.col("game_type").is_in(["REG", "WC", "DIV", "CON", "SB"]))
    if df.is_empty(): return [], None, "no unplayed games on the schedule"
    week = df.select(pl.col("week").min()).item()
    rows = df.filter(pl.col("week") == week).sort([c for c in ("gameday", "gametime") if c in df.columns]).to_dicts()
    return [{"game_id": r.get("game_id"), "week": week, "date": str(r.get("gameday")), "time": str(r.get("gametime")),
             "away": r.get("away_team"), "home": r.get("home_team")} for r in rows], week, None

def _team_points():
    """Projected points per team from the trained game model, when it exists."""
    try:
        import predictor
        out = {}
        for g in predictor.current_predictions().get("games", []):
            if g.get("projected_home") is not None:
                out[g["home"]] = g["projected_home"]; out[g["away"]] = g["projected_away"]
        return out
    except Exception:
        return {}

def _market_team_points():
    """Implied team points from the cached game odds (spread + total), median across books."""
    try:
        import odds_feed, best_bets
        cached = odds_feed.featured()
    except Exception:
        return {}
    if not cached.get("ok"): return {}
    abbrs = {}
    for ab, full in best_bets.TEAM.items(): abbrs.setdefault(full, []).append(ab)
    out = {}
    for e in cached.get("data", []):
        home, away = e.get("home_team"), e.get("away_team")
        totals, spreads = [], []
        for b in e.get("bookmakers", []):
            for m in b.get("markets", []):
                for o in m.get("outcomes", []):
                    if m.get("key") == "totals" and str(o.get("name")).lower() == "over" and o.get("point") is not None:
                        totals.append(_f(o["point"]))
                    if m.get("key") == "spreads" and o.get("name") == home and o.get("point") is not None:
                        spreads.append(_f(o["point"]))
        if not totals or not spreads: continue
        med = lambda xs: sorted(xs)[len(xs) // 2]
        total, spread = med(totals), med(spreads)
        for ab in abbrs.get(home, []): out[ab] = round(total / 2 - spread / 2, 1)
        for ab in abbrs.get(away, []): out[ab] = round(total / 2 + spread / 2, 1)
    return out

def _qb_starters(plays, pos):
    """Starting QB = most dropbacks in the team's most recent game."""
    latest, counts = {}, {}
    for p in plays:
        qb = p.get("passer_player_id")
        if not qb or pos.get(qb) != "QB": continue
        t, wk = p["posteam"], _f(p.get("week"))
        if wk > latest.get(t, -1): latest[t] = wk; counts[t] = {}
        if wk == latest[t]: counts[t][qb] = counts[t].get(qb, 0) + 1
    return {t: max(c, key=c.get) for t, c in counts.items() if c}

def _named_qbs(qb_starter, names):
    """V5.3: a starter named in data/starting_qbs.json beats 'most dropbacks last game'."""
    try:
        import context_overlay, news_injuries as ni
        named = context_overlay.starting_qbs()
    except Exception:
        return qb_starter
    if not named: return qb_starter
    by_name = {ni.norm(n): pid for pid, n in names.items()}
    out = dict(qb_starter)
    for team, v in named.items():
        pid = by_name.get(ni.norm(v["starter"]))
        if pid: out[team] = pid
    return out

def _team_recent_games(plays, n=3):
    games = {}
    for p in plays: games.setdefault(p["posteam"], {})[p["game_id"]] = _f(p.get("week"))
    return {t: [g for g, _ in sorted(gs.items(), key=lambda x: x[1])[-n:]] for t, gs in games.items()}

def _recent_for(p, team, recent, n=3):
    """A traded player's recent games are his own (with his old team), not his new team's."""
    if p.get("moved_from"):
        return [g for g, _ in sorted(p["games"].items(), key=lambda x: x[1]["week"])[-n:]]
    return recent.get(team, [])

def _assign_roles(rows, players, qb_starter, recent):
    """Depth role from the team's last 3 games (missed games count as zero), so backups and benched/injured players drop."""
    groups = {}
    for r in rows:
        p = players[r["player_id"]]; last3 = _recent_for(p, r["team"], recent); last2 = last3[-2:]
        g = p["games"]
        r["_score"] = sum(g[x]["tgt"] + g[x]["car"] + 2 * (g[x]["rz_tgt"] + g[x]["rz_car"]) for x in last3 if x in g)
        r["_rz"] = sum(g[x]["rz_tgt"] + g[x]["rz_car"] for x in last3 if x in g)
        r["active"] = any(x in g for x in last2) or (r["position"] == "QB" and r["player_id"] == qb_starter.get(r["team"]))
        groups.setdefault((r["team"], r["position"]), []).append(r)
    for (team, pos), grp in groups.items():
        grp.sort(key=lambda r: (r["active"], r["_score"]), reverse=True)
        rz_total = sum(r["_rz"] for r in grp) or 1
        for i, r in enumerate(grp, 1):
            rank = (1 if r["player_id"] == qb_starter.get(team) else 2) if pos == "QB" else i
            share = r["_rz"] / rz_total
            r["role"] = f"{pos}{rank}"; r["rz_share_last3"] = round(share, 3)
            r["starter"] = bool(r["active"] and (
                (pos == "QB" and rank == 1) or (pos == "WR" and rank <= 3) or
                (pos == "RB" and (rank == 1 or (rank == 2 and share >= .35))) or
                (pos == "TE" and (rank == 1 or (rank == 2 and share >= .45)))))
    for r in rows: r.pop("_score", None); r.pop("_rz", None)

def _verdict(r):
    if r.get("book_odds") is None: return "NO PRICE"
    if (r.get("ev") or 0) >= .05 and (r.get("edge") or 0) >= .03: return "BET"
    if (r.get("ev") or 0) > 0: return "LEAN"
    return "NO VALUE"

def _injury_status(name, team):
    try:
        import prop_model
        return prop_model._injury_status(name, team)
    except Exception:
        return None

def _exclude(status):
    s = str(status or "").lower()
    return any(k in s for k in ("out", "injured reserve", "pup", "nfi", "suspend", "doubtful")) or s.strip() == "ir"


# ---------------------------------------------------------------- core engine
def _aggregate(plays, pos):
    """Defense-allowed totals by (stat, position) and per-player usage."""
    d_games, d_stats = {}, {}
    players = {}
    for p in plays:
        off, dfn, g = p["posteam"], p["defteam"], p["game_id"]
        d_games.setdefault(dfn, set()).add(g)
        yl = _f(p.get("yardline_100"), 99); rz = yl <= 20
        rid, ruid = p.get("receiver_player_id"), p.get("rusher_player_id")
        td_id = p.get("td_player_id") if _f(p.get("touchdown")) == 1 and p.get("td_team") in (None, off) else None
        if rid:
            kind, pid = "rec", rid
        elif ruid:
            kind, pid = "rush", ruid
        else:
            continue
        ppos = pos.get(pid)
        if ppos not in POSITIONS: continue
        scored = td_id is not None and td_id == pid
        yds = _f(p.get("receiving_yards") if kind == "rec" else p.get("rushing_yards"))
        s = d_stats.setdefault(dfn, {})
        def add(stat, v=1.0): s[(stat, ppos)] = s.get((stat, ppos), 0.0) + v
        if kind == "rec":
            if rz: add("rz_targets")
            add("targets"); add("rec_yds", yds)
            if scored: add("rec_tds"); add("tds")
        else:
            if rz: add("rz_carries")
            add("carries"); add("rush_yds", yds)
            if scored: add("rush_tds"); add("tds")
        pl_ = players.setdefault(pid, {"pos": ppos, "games": {}, "last_week": -1, "team": off})
        if _f(p.get("week")) >= pl_["last_week"]:
            pl_["last_week"] = _f(p.get("week")); pl_["team"] = off
        gs = pl_["games"].setdefault(g, {"week": _f(p.get("week")), "rz_tgt": 0, "rz_car": 0, "tgt": 0, "car": 0,
                                         "rz_rec_td": 0, "rz_rush_td": 0, "rec_td": 0, "rush_td": 0, "gl_car": 0,
                                         "rec_yds": 0.0, "rush_yds": 0.0})
        if kind == "rec":
            gs["tgt"] += 1; gs["rec_yds"] += yds; gs["rz_tgt"] += rz; gs["rec_td"] += scored; gs["rz_rec_td"] += scored and rz
        else:
            gs["car"] += 1; gs["rush_yds"] += yds; gs["rz_car"] += rz; gs["gl_car"] += yl <= 5; gs["rush_td"] += scored; gs["rz_rush_td"] += scored and rz
    return d_games, d_stats, players

def _league_rates(players):
    """TD per opportunity by position, red zone vs outside it."""
    agg = {}
    for p in players.values():
        a = agg.setdefault(p["pos"], {k: 0 for k in ("rz_tgt", "tgt", "rz_car", "car", "rz_rec_td", "rec_td", "rz_rush_td", "rush_td")})
        for g in p["games"].values():
            for k in a: a[k] += g[k]
    out = {}
    for pos, a in agg.items():
        out[pos] = {"rz_tgt": a["rz_rec_td"] / a["rz_tgt"] if a["rz_tgt"] else 0.0,
                    "nrz_tgt": (a["rec_td"] - a["rz_rec_td"]) / (a["tgt"] - a["rz_tgt"]) if a["tgt"] > a["rz_tgt"] else 0.0,
                    "rz_car": a["rz_rush_td"] / a["rz_car"] if a["rz_car"] else 0.0,
                    "nrz_car": (a["rush_td"] - a["rz_rush_td"]) / (a["car"] - a["rz_car"]) if a["car"] > a["rz_car"] else 0.0}
    return out

def _usage(p):
    games = sorted(p["games"].values(), key=lambda g: g["week"])
    n = len(games)
    def pg(k, rows): return sum(g[k] for g in rows) / len(rows) if rows else 0.0
    out = {}
    for k in ("rz_tgt", "tgt", "rz_car", "car", "gl_car", "rec_yds", "rush_yds"):
        season = pg(k, games)
        out[k] = .6 * season + .4 * pg(k, games[-3:]) if n >= 4 else season
    tot = {k: sum(g[k] for g in games) for k in ("rz_tgt", "rz_car", "rz_rec_td", "rz_rush_td", "rec_td", "rush_td", "tgt", "car")}
    return out, tot, n

def _ranks(d_games, d_stats):
    per_game = {t: {k: v / len(d_games[t]) for k, v in d_stats.get(t, {}).items()} for t in d_games}
    ranks, league = {}, {}
    for stat, pos, _ in CATEGORIES + [("rec_tds", "WR", ""), ("rec_tds", "TE", ""), ("rush_tds", "QB", ""), ("rec_tds", "QB", "")]:
        key = (stat, pos)
        vals = {t: per_game[t].get(key, 0.0) for t in per_game}
        league[key] = sum(vals.values()) / len(vals) if vals else 0.0
        for t, v in vals.items():
            ranks.setdefault(t, {})[key] = 1 + sum(1 for x in vals.values() if x > v)
    return per_game, ranks, league

def _defense_factor(team, pos, leaks, per_game, league, n_games):
    """Shrunk ratio of what this defense allows to this position vs league average."""
    vol_key, td_key = (leaks[0], pos), (leaks[1], pos)
    lv, lt = league.get(vol_key, 0), league.get(td_key, 0)
    if not lv or not lt: return 1.0
    vol = per_game.get(team, {}).get(vol_key, 0) / lv
    td = per_game.get(team, {}).get(td_key, 0) / lt
    raw = .6 * vol + .4 * td                 # volume is stickier than TD counts
    w = n_games / (n_games + 6)              # few games => stay near average
    return _cap(1 + w * (raw - 1), .70, 1.40)


# ---------------------------------------------------------------- scheme layer
def _scheme_tables(plays_by_season, chart_by_season, pos):
    """Defense man/blitz/box tendencies and each player's role split by man vs zone and blitz vs no blitz."""
    d = {}          # defense -> weighted counts
    team_game = {}  # (team, game) -> counts of labelled dropbacks by state
    player = {}     # pid -> counts of targets/scrambles by state
    for season, plays in plays_by_season.items():
        chart = chart_by_season.get(season) or {}
        if not chart: continue
        w = 1.0 if season == LIVE_SEASON else PRIOR_WEIGHT
        for p in plays:
            c = chart.get((p["game_id"], int(_f(p.get("play_id")))))
            if not c: continue
            rz = _f(p.get("yardline_100"), 99) <= 20
            dd = d.setdefault(p["defteam"], {k: 0.0 for k in ("db", "man", "db_rz", "man_rz", "rush_lbl", "blitz", "run_rz", "box_rz")})
            dd.setdefault("shells", {})
            dropback = _f(p.get("qb_dropback")) == 1 or p.get("play_type") == "pass"
            if dropback and c["cov"]:
                dd["db"] += w; dd["man"] += w * (c["cov"] == "man")
                if rz: dd["db_rz"] += w; dd["man_rz"] += w * (c["cov"] == "man")
            if dropback and c.get("shell") and season == LIVE_SEASON:
                dd["shells"][c["shell"]] = dd["shells"].get(c["shell"], 0) + 1
            if dropback and c["blitz"] is not None:
                dd["rush_lbl"] += w; dd["blitz"] += w * c["blitz"]
            if p.get("play_type") == "run" and rz and c["box"] is not None and not _f(p.get("qb_scramble")):
                dd["run_rz"] += w; dd["box_rz"] += w * c["box"]
            if season != LIVE_SEASON or not dropback: continue   # player roles: current season only
            tg = team_game.setdefault((p["posteam"], p["game_id"]), {"man": 0, "zone": 0, "blitz": 0, "noblitz": 0})
            if c["cov"]: tg[c["cov"]] += 1
            if c["blitz"] is not None: tg["blitz" if c["blitz"] else "noblitz"] += 1
            actor = p.get("receiver_player_id") or (p.get("rusher_player_id") if _f(p.get("qb_scramble")) else None)
            if not actor: continue
            a = player.setdefault(actor, {"man": 0, "zone": 0, "blitz": 0, "noblitz": 0, "games": set(),
                                          "yds_man": 0.0, "yds_zone": 0.0, "td_man": 0, "td_zone": 0})
            yds = _f(p.get("receiving_yards")) if p.get("receiver_player_id") == actor else 0.0
            td = _f(p.get("touchdown")) == 1 and p.get("td_player_id") == actor
            if c["cov"]:
                a[c["cov"]] += 1; a["yds_" + c["cov"]] += yds; a["td_" + c["cov"]] += td
            if c["blitz"] is not None: a["blitz" if c["blitz"] else "noblitz"] += 1
    if not d: return None
    lg_db = sum(x["db"] for x in d.values()); lg_man = sum(x["man"] for x in d.values()) / lg_db if lg_db else .3
    lg_rl = sum(x["rush_lbl"] for x in d.values()); lg_blitz = sum(x["blitz"] for x in d.values()) / lg_rl if lg_rl else .25
    lg_run = sum(x["run_rz"] for x in d.values()); lg_box = sum(x["box_rz"] for x in d.values()) / lg_run if lg_run else None
    lg_rz_db = sum(x["db_rz"] for x in d.values()); lg_man_rz = sum(x["man_rz"] for x in d.values()) / lg_rz_db if lg_rz_db else lg_man
    defense = {}
    for t, x in d.items():
        man = (x["man"] + 150 * lg_man) / (x["db"] + 150)
        man_rz = (x["man_rz"] + 40 * man * (lg_man_rz / lg_man if lg_man else 1)) / (x["db_rz"] + 40)
        blitz = (x["blitz"] + 150 * lg_blitz) / (x["rush_lbl"] + 150)
        box = (x["box_rz"] + 20 * lg_box) / (x["run_rz"] + 20) if lg_box is not None else None
        sh = x.get("shells", {}); tot_sh = sum(sh.values())
        top = sorted(sh.items(), key=lambda kv: kv[1], reverse=True)[:3]
        defense[t] = {"man_rate": man, "man_rate_rz": man_rz, "blitz_rate": blitz, "rz_box": box,
                      "charted_dropbacks": round(x["db"]),
                      "top_shells": [{"shell": k.title(), "rate": round(v / tot_sh, 3)} for k, v in top] if tot_sh >= 40 else []}
    # Player games: a team-game counts toward a player's denominator only if he recorded a play in it.
    for p in plays_by_season.get(LIVE_SEASON, []):
        for k in ("receiver_player_id", "rusher_player_id"):
            if p.get(k) in player: player[p[k]]["games"].add((p["posteam"], p["game_id"]))
    return {"defense": defense, "team_game": team_game, "player": player,
            "league": {"man_rate": lg_man, "man_rate_rz": lg_man_rz, "blitz_rate": lg_blitz, "rz_box": lg_box}}

def _split_ratio(a, team_game, s1, s2, opp_rate, k=60):
    """Player opportunity share under state1 vs state2, re-weighted to the opponent's mix, / his overall share."""
    den1 = sum(team_game.get(g, {}).get(s1, 0) for g in a["games"])
    den2 = sum(team_game.get(g, {}).get(s2, 0) for g in a["games"])
    if den1 + den2 < 80: return None
    overall = (a[s1] + a[s2]) / (den1 + den2)
    if overall <= 0: return None
    sh1 = (a[s1] + k * overall) / (den1 + k)
    sh2 = (a[s2] + k * overall) / (den2 + k)
    base_mix = den1 / (den1 + den2)
    base = base_mix * sh1 + (1 - base_mix) * sh2
    return (opp_rate * sh1 + (1 - opp_rate) * sh2) / base, sh1 / overall, sh2 / overall

def _position_profile(team, ranks):
    """How a defense holds up vs each position: average of its yards / TD / red-zone-target ranks (1 = allows most)."""
    out = {}
    for pos in ("WR", "TE", "RB"):
        rk = [ranks.get(team, {}).get(k) for k in (("rec_yds", pos), ("tds", pos), ("rz_targets", pos))]
        rk = [x for x in rk if x]
        if not rk: continue
        avg = sum(rk) / len(rk)
        label = "Weak" if avg <= 10 else "Tough" if avg >= 23 else "Average"
        out[pos] = {"label": label, "avg_rank": round(avg, 1), "yards_rank": rk[0],
                    "td_rank": ranks.get(team, {}).get(("tds", pos)), "rz_targets_rank": ranks.get(team, {}).get(("rz_targets", pos))}
    return out

def _receiver_matchups(rows, scheme, ranks):
    out = []
    for r in rows:
        if r["position"] not in ("WR", "TE", "RB") or not r.get("starter") or not r.get("opponent"): continue
        if r["position"] == "RB" and r["targets_pg"] < 2.5: continue
        opp = r["opponent"]; prof = _position_profile(opp, ranks); mine = prof.get(r["position"], {})
        row = {k: r[k] for k in ("player", "team", "opponent", "position", "role", "targets_pg", "proj_rec_yds",
                                 "law_td_prob", "injury_status", "news")}
        row.update({"defense_vs_position": mine, "defense_profile": prof, "coverage": None, "scheme_fit": None})
        a = scheme["player"].get(r["player_id"]) if scheme else None
        dz = scheme["defense"].get(opp) if scheme else None
        if a and dz:
            tg = scheme["team_game"]
            den_m = sum(tg.get(g, {}).get("man", 0) for g in a["games"]); den_z = sum(tg.get(g, {}).get("zone", 0) for g in a["games"])
            if den_m >= 25 and den_z >= 25:
                ypd_m, ypd_z = a["yds_man"] / den_m, a["yds_zone"] / den_z
                tsh_m, tsh_z = a["man"] / den_m, a["zone"] / den_z
                ydsview = {"m": a["yds_man"], "z": a["yds_zone"], "games": a["games"]}
                tgv = {g: {"m": v.get("man", 0), "z": v.get("zone", 0)} for g, v in tg.items()}
                fit = _split_ratio(ydsview, tgv, "m", "z", dz["man_rate"], k=60)
                bl = _split_ratio(a, tg, "blitz", "noblitz", dz["blitz_rate"])
                fit_x = (fit[0] if fit else 1.0) * (bl[0] if bl else 1.0)
                better = "man" if ypd_m > ypd_z * 1.12 else "zone" if ypd_z > ypd_m * 1.12 else "both"
                row["coverage"] = {"target_share_vs_man": round(tsh_m, 3), "target_share_vs_zone": round(tsh_z, 3),
                                   "yds_per_dropback_vs_man": round(ypd_m, 2), "yds_per_dropback_vs_zone": round(ypd_z, 2),
                                   "tds_vs_man": a["td_man"], "tds_vs_zone": a["td_zone"], "better_vs": better,
                                   "dropbacks_sample": den_m + den_z,
                                   "opp_man_rate": round(dz["man_rate"], 3), "opp_zone_rate": round(1 - dz["man_rate"], 3),
                                   "opp_blitz_rate": round(dz["blitz_rate"], 3), "opp_top_shells": dz.get("top_shells", []),
                                   "blitz_note": (None if not bl else "better vs blitz" if bl[1] > bl[2] * 1.1 else "worse vs blitz" if bl[2] > bl[1] * 1.1 else None)}
                row["scheme_fit"] = round(_cap(fit_x, .7, 1.4), 3)
        fit_x = row["scheme_fit"]
        fav_scheme = fit_x is not None and fit_x >= 1.05; bad_scheme = fit_x is not None and fit_x <= .95
        weak = mine.get("label") == "Weak"; tough = mine.get("label") == "Tough"
        row["verdict"] = ("SMASH" if fav_scheme and weak else "GOOD" if (fav_scheme and not tough) or (weak and not bad_scheme)
                          else "AVOID" if (bad_scheme and tough) or (bad_scheme and not weak) or (tough and not fav_scheme) else "NEUTRAL")
        why = []
        if row["coverage"]:
            c = row["coverage"]
            lean = "man-heavy" if c["opp_man_rate"] >= .35 else "zone-heavy" if c["opp_man_rate"] <= .25 else "balanced"
            why.append(f"better vs {c['better_vs']}" if c["better_vs"] != "both" else "similar vs man and zone")
            why.append(f"{opp} is {lean} ({c['opp_man_rate']:.0%} man)")
            if c.get("blitz_note"): why.append(f"{c['blitz_note']}; {opp} blitzes {c['opp_blitz_rate']:.0%}")
        if mine: why.append(f"{opp} is {mine['label'].lower()} vs {r['position']}s (yds allowed rank {mine['yards_rank']})")
        row["why"] = why
        out.append(row)
    order = {"SMASH": 0, "GOOD": 1, "NEUTRAL": 2, "AVOID": 3}
    out.sort(key=lambda x: (order[x["verdict"]], -(x["scheme_fit"] or 1) * (x["proj_rec_yds"] or 0)))
    return out

def _run_profile(team, per_game, ranks):
    """How a defense holds up vs RB runs: rushing yards/g rank, yards per carry and its rank (1 = allows most)."""
    allowed = {t: per_game[t].get(("rush_yds", "RB"), 0.0) for t in per_game}
    ypc = {t: (per_game[t].get(("rush_yds", "RB"), 0.0) / per_game[t][("carries", "RB")]) if per_game[t].get(("carries", "RB")) else 0.0
           for t in per_game}
    if team not in allowed:
        return {}
    yr = 1 + sum(1 for v in allowed.values() if v > allowed[team])
    pr = 1 + sum(1 for v in ypc.values() if v > ypc[team])
    avg = (yr + pr) / 2
    return {"label": "Weak" if avg <= 10 else "Tough" if avg >= 23 else "Average", "yards_rank": yr, "ypc_rank": pr,
            "rush_yds_pg": round(allowed[team], 1), "ypc": round(ypc[team], 2),
            "league_ypc": round(sum(ypc.values()) / len(ypc), 2) if ypc else None,
            "td_rank": ranks.get(team, {}).get(("rush_tds", "RB"))}


def _rush_matchups(rows, per_game, ranks, scheme):
    """Starting / lead RBs: carries, projected rushing yards and how the run defense + game script set up."""
    out = []
    for r in rows:
        if r["position"] != "RB" or not r.get("opponent") or r.get("carries_pg", 0) < 6: continue
        opp = r["opponent"]; prof = _run_profile(opp, per_game, ranks)
        gs = None
        try: gs = game_script.script_for(r["team"])
        except Exception: pass
        run_vol = gs["rush_mult"] / gs["plays_mult"] if gs else 1.0
        box = scheme["defense"][opp]["rz_box"] if scheme and opp in scheme.get("defense", {}) else None
        weak, tough = prof.get("label") == "Weak", prof.get("label") == "Tough"
        good_script, bad_script = run_vol >= 1.03, run_vol <= .97
        verdict = ("SMASH" if weak and not bad_script else "GOOD" if (good_script and not tough) or (weak and bad_script)
                   else "AVOID" if tough and not good_script else "NEUTRAL")
        why = []
        if prof: why.append(f"{opp} allows {prof['rush_yds_pg']} RB rush yds/g ({_ordinal(prof['yards_rank'])} in the league), {prof['ypc']} yds/carry (league {prof['league_ypc']})")
        if gs: why.append(f"game script: {gs['label']} (run x{run_vol:.2f})")
        if box is not None: why.append(f"{opp} red-zone box {box:.1f}")
        out.append({k: r.get(k) for k in ("player", "team", "opponent", "role", "carries_pg", "targets_pg", "proj_rush_yds",
                                          "proj_rec_yds", "law_td_prob", "injury_status", "news", "starter")}
                   | {"run_defense": prof, "run_volume": round(run_vol, 3), "verdict": verdict, "why": why})
    order = {"SMASH": 0, "GOOD": 1, "NEUTRAL": 2, "AVOID": 3}
    out.sort(key=lambda x: (order[x["verdict"]], -(x["proj_rush_yds"] or 0)))
    return out


def _team_matchups(slate, receivers, rushers, per_game, ranks):
    """Team vs team: each offense against the other defense, through the air and on the ground."""
    games = []
    for g in slate:
        sides = []
        for off, dfn in ((g["away"], g["home"]), (g["home"], g["away"])):
            prof = _position_profile(dfn, ranks); run = _run_profile(dfn, per_game, ranks)
            gs = None
            try: gs = game_script.script_for(off)
            except Exception: pass
            pass_ranks = [prof[p]["avg_rank"] for p in ("WR", "TE") if p in prof]
            pass_rank = sum(pass_ranks) / len(pass_ranks) if pass_ranks else 16.5
            run_rank = (run["yards_rank"] + run["ypc_rank"]) / 2 if run else 16.5
            pass_vol = gs["pass_mult"] / gs["plays_mult"] if gs else 1.0
            run_vol = gs["rush_mult"] / gs["plays_mult"] if gs else 1.0
            # 0-100: how soft the defense is (rank 1 = allows most), nudged by expected volume.
            pass_score = round(_cap((33 - pass_rank) / 32 * 100 * pass_vol, 0, 100))
            run_score = round(_cap((33 - run_rank) / 32 * 100 * run_vol, 0, 100))
            if max(pass_score, run_score) < 40: lean = "Tough spot both ways"
            elif pass_score >= run_score + 12: lean = "Attack through the air"
            elif run_score >= pass_score + 12: lean = "Attack on the ground"
            else: lean = "Balanced matchup"
            sides.append({"offense": off, "defense": dfn, "pass_score": pass_score, "run_score": run_score, "lean": lean,
                          "pass_defense": prof, "run_defense": run, "script": gs,
                          "receivers": [r for r in receivers if r["team"] == off and r["position"] != "RB"][:4],
                          "rushers": [r for r in rushers if r["team"] == off][:2]})
        games.append({**g, "label": f"{g['away']} @ {g['home']}", "sides": sides})
    return games

def _csv_coverage():
    """Fallback: user-supplied charted splits (see COVERAGE_MATCHUP_SETUP.md)."""
    try:
        import coverage_matchups
    except Exception:
        return None
    players, pe = coverage_matchups._read("coverage_player_splits.csv", {"player", "team", "season", "coverage", "routes", "targets", "source"})
    teams, te = coverage_matchups._read("coverage_team_rates.csv", {"team", "season", "zone_rate", "man_rate", "source"})
    if pe or te: return None
    t = {r["team"].strip().upper(): _f(r["man_rate"], None) for r in teams if r["season"].strip() == str(LIVE_SEASON)}
    sp = {}
    for r in players:
        if r["season"].strip() != str(LIVE_SEASON): continue
        c = r["coverage"].strip().lower()
        if c in ("man", "zone"):
            sp.setdefault(_norm(r["player"]), {})[c] = (_f(r["routes"]), _f(r["targets"]))
    return {"team_man": t, "splits": sp} if t and sp else None


# ---------------------------------------------------------------- odds (disk cache only)
def _anytime_odds():
    best = {}
    for path in glob.glob(str(ODDS_CACHE / "props_*.json")):
        try:
            data = json.loads(Path(path).read_text()).get("data") or {}
        except Exception:
            continue
        if not isinstance(data, dict): continue
        try:  # ignore lines from games that already kicked off (old weeks stay in the cache)
            from datetime import datetime, timezone, timedelta
            ko = datetime.fromisoformat(str(data.get("commence_time")).replace("Z", "+00:00"))
            if ko < datetime.now(timezone.utc) - timedelta(hours=4): continue
        except ValueError:
            continue
        for b in data.get("bookmakers", []):
            book = b.get("title") or b.get("key")
            for m in b.get("markets", []):
                key = m.get("key")
                if key not in ("player_anytime_td",): continue
                for o in m.get("outcomes", []):
                    side = str(o.get("name") or "").lower()
                    player = o.get("description") if side in ("yes", "no", "over", "under") else o.get("name")
                    if side in ("no", "under") or not player or o.get("price") is None: continue
                    k = _norm(player)
                    if k not in best or _f(o["price"]) > _f(best[k]["price"]):
                        best[k] = {"price": o["price"], "book": book}
    return best


# ---------------------------------------------------------------- public API
def _build():
    notes = []
    slate, week, err = _slate()
    if err: notes.append(f"Schedule: {err}")
    plays_cur, e1 = _plays(LIVE_SEASON)
    plays_prev, e2 = _plays(LIVE_SEASON - 1)
    weeks_played = len({p["week"] for p in plays_cur})
    rank_season = LIVE_SEASON if weeks_played >= 2 else LIVE_SEASON - 1
    rank_plays = plays_cur if rank_season == LIVE_SEASON else plays_prev
    if not rank_plays:
        return {"status": "NO_PLAY_BY_PLAY", "games": [], "players": [], "notes": [x for x in (e1, e2) if x] + notes}
    if rank_season != LIVE_SEASON:
        notes.append(f"Fewer than 2 weeks of {LIVE_SEASON} data, so ranks and usage use {rank_season}.")
    pos, names = _positions([LIVE_SEASON, LIVE_SEASON - 1])
    if not pos:
        return {"status": "NO_ROSTERS", "games": [], "players": [], "notes": ["Could not load rosters to assign positions."] + notes}

    d_games, d_stats, players = _aggregate(rank_plays, pos)
    try:
        import news_injuries as _ni
        _moves = _ni.roster_moves()
    except Exception:
        _moves = {}
    for _pid, _p in players.items():
        _new = _moves.get(_ni.norm(names.get(_pid, ""))) if _moves else None
        if _new and _new != _p["team"]:
            _p["moved_from"] = _p["team"]; _p["team"] = _new
    if _moves: notes.append(f"{len(_moves)} roster move(s) applied from data/roster_moves.json.")
    per_game, ranks, league = _ranks(d_games, d_stats)
    _cache["defense"] = {"per_game": per_game, "d_games": d_games, "season": rank_season}
    _, _, prev_players = _aggregate(plays_prev, pos) if plays_prev and rank_season == LIVE_SEASON else (None, None, {})
    rates_pool = dict(prev_players); rates_pool.update({f"cur_{k}": v for k, v in players.items()})
    lrates = _league_rates(rates_pool)

    # Scheme layer
    chart = {}
    for s in (LIVE_SEASON, LIVE_SEASON - 1):
        c, cerr = _charting(s)
        if c: chart[s] = c
        if cerr: notes.append(f"Coverage charting: {cerr}")
    scheme = _scheme_tables({LIVE_SEASON: plays_cur, LIVE_SEASON - 1: plays_prev}, chart, pos) if chart else None
    csv_cov = None if scheme else _csv_coverage()
    if scheme:
        notes.append("Man/zone, blitz and box tendencies from nflverse participation charting"
                     + ("" if LIVE_SEASON in chart else f" ({LIVE_SEASON - 1} only; scheme may have changed)") + ".")
    elif csv_cov:
        notes.append("Man/zone from your coverage CSV files (data/coverage_*.csv).")
    else:
        notes.append("No man/zone charting available, so the scheme factor is neutral (1.00) for everyone.")

    import news_injuries as ni
    inj_rows, inj_notes = ni.report()
    notes.extend(inj_notes)
    if not inj_rows: notes.append("No injury report could be loaded, so injured players are not filtered out. Add them to data/player_status_overrides.json.")
    def status_of(name, team):
        r = inj_rows.get(ni.norm(name))
        return r if r and (not r.get("team") or not team or r["team"] == team) else None
    points = _market_team_points(); points_src = "sportsbook"
    if points:
        notes.append("Team totals come from the cached sportsbook spread and total.")
    else:
        points = _team_points(); points_src = "model"
        notes.append("No cached game odds, so team totals come from the game model." if points
                     else "No cached game odds and no trained game model, so no team-total adjustment.")
    odds = _anytime_odds()
    if not odds: notes.append("No cached anytime-TD prices, so picks are ranked by TD chance only. Run update_sunday_props.py to price them (uses credits).")

    opp_of = {}
    for g in slate:
        opp_of[g["home"]] = g["away"]; opp_of[g["away"]] = g["home"]

    # Pass 1: usage + availability for everyone on the slate; work that injured starters leave behind.
    recent = _team_recent_games(rank_plays)
    pre, vac, active_sum = {}, {}, {}
    for pid, p in players.items():
        team = p["team"]
        if slate and team not in opp_of: continue
        usage, tot, n = _usage(p)
        if n == 0: continue
        st = status_of(names.get(pid, pid), team)
        out = bool(st and ni.is_out(st["status"]))
        pre[pid] = (usage, tot, n, st, out)
        played_recently = any(g in p["games"] for g in _recent_for(p, team, recent)[-2:])
        rush_pos = p["pos"] == "RB"
        if out and played_recently:
            v = vac.setdefault(team, {"tgt": 0, "rz_tgt": 0, "car": 0, "rz_car": 0, "rec_yds": 0, "rush_yds": 0, "names": []})
            for k in ("tgt", "rz_tgt", "rec_yds"): v[k] += usage[k]
            if rush_pos:
                for k in ("car", "rz_car", "rush_yds"): v[k] += usage[k]
            if usage["tgt"] + usage["car"] >= 3: v["names"].append(_short(names.get(pid, pid)))
        elif not out and played_recently:
            a = active_sum.setdefault(team, {"tgt": 0, "car": 0})
            a["tgt"] += usage["tgt"]; a["car"] += usage["car"] if rush_pos else 0

    rows = []
    for pid, p in players.items():
        team = p["team"]; opp = opp_of.get(team)
        if pid not in pre: continue
        usage, tot, n, st, out = pre[pid]
        if out: continue
        usage = dict(usage); ppos = p["pos"]; name = names.get(pid, pid); boost_note = None
        v = vac.get(team); a = active_sum.get(team)
        if v and a and any(g in p["games"] for g in recent.get(team, [])[-2:]):
            share_t = usage["tgt"] / a["tgt"] if a["tgt"] else 0
            share_c = usage["car"] / a["car"] if a["car"] and ppos == "RB" else 0
            add = {k: .8 * v[k] * share_t for k in ("tgt", "rz_tgt", "rec_yds")}
            add.update({k: .8 * v[k] * share_c for k in ("car", "rz_car", "rush_yds")})
            for k, x in add.items(): usage[k] += x
            if (add["tgt"] + add["car"]) >= 1 and v["names"]:
                boost_note = f"+{add['tgt'] + add['car']:.1f} touches/g with {', '.join(v['names'][:2])} out"
        if (usage["rz_tgt"] + usage["rz_car"] + usage["tgt"] / 6 + usage["car"] / 8) < .25: continue
        lr = lrates.get(ppos, {})
        r_rz_tgt = (tot["rz_rec_td"] + 12 * lr.get("rz_tgt", 0)) / (tot["rz_tgt"] + 12)
        r_rz_car = (tot["rz_rush_td"] + 15 * lr.get("rz_car", 0)) / (tot["rz_car"] + 15)
        lam_rec = usage["rz_tgt"] * r_rz_tgt + max(0, usage["tgt"] - usage["rz_tgt"]) * lr.get("nrz_tgt", 0)
        lam_rush = usage["rz_car"] * r_rz_car + max(0, usage["car"] - usage["rz_car"]) * lr.get("nrz_car", 0)
        base_lam = lam_rec + lam_rush
        if base_lam <= 0: continue

        reasons, def_rec, def_rush = ([boost_note] if boost_note else []), 1.0, 1.0
        if opp:
            ng = len(d_games.get(opp, ())) or 1
            def_rec = _defense_factor(opp, ppos, REC_LEAKS, per_game, league, ng)
            def_rush = _defense_factor(opp, ppos, RUSH_LEAKS, per_game, league, ng)
            yf = {}
            for kind, stat in (("rec", "rec_yds"), ("rush", "rush_yds")):
                lv = league.get((stat, ppos), 0)
                raw = per_game.get(opp, {}).get((stat, ppos), 0) / lv if lv else 1.0
                yf[kind] = _cap(1 + ng / (ng + 4) * (raw - 1), .75, 1.35)
            for stat, cpos, label in CATEGORIES:
                rk = ranks.get(opp, {}).get((stat, cpos))
                if cpos == ppos and rk and rk <= SHOW_RANK:
                    reasons.append(f"{opp} D allows {_ordinal(rk)} {label}")
        else:
            yf = {"rec": 1.0, "rush": 1.0}

        sch_rec, sch_rush, scheme_detail = 1.0, 1.0, {}
        if opp and scheme and opp in scheme["defense"]:
            dz = scheme["defense"][opp]; lg = scheme["league"]
            scheme_detail = {"opp_man_rate_rz": round(dz["man_rate_rz"], 3), "opp_man_rate": round(dz["man_rate"], 3),
                             "opp_blitz_rate": round(dz["blitz_rate"], 3),
                             "opp_rz_box": round(dz["rz_box"], 2) if dz["rz_box"] is not None else None}
            a = scheme["player"].get(pid)
            if a and ppos in ("WR", "TE", "RB"):
                cov = _split_ratio(a, scheme["team_game"], "man", "zone", dz["man_rate_rz"])
                if cov:
                    f = _cap(cov[0], .85, 1.18); sch_rec *= f
                    scheme_detail.update(vs_man=round(cov[1], 2), vs_zone=round(cov[2], 2))
                    if abs(f - 1) >= .03:
                        better = "man" if cov[1] > cov[2] else "zone"
                        heavy = "man-heavy" if dz["man_rate_rz"] > lg["man_rate_rz"] else "zone-heavy"
                        reasons.append(f"role grows vs {better}; {opp} is {heavy} in RZ ({dz['man_rate_rz']:.0%} man)")
                bl = _split_ratio(a, scheme["team_game"], "blitz", "noblitz", dz["blitz_rate"])
                if bl:
                    f = _cap(bl[0], .9, 1.12); sch_rec *= f
                    if abs(f - 1) >= .03:
                        reasons.append(f"{'hot-read target vs' if bl[1] > bl[2] else 'loses looks vs'} blitz; {opp} blitzes {dz['blitz_rate']:.0%}")
            if a and ppos == "QB":
                cov = _split_ratio(a, scheme["team_game"], "man", "zone", dz["man_rate_rz"], k=120)
                if cov:
                    f = _cap(1 + .5 * (cov[0] - 1), .88, 1.15); sch_rush *= f
                    if abs(f - 1) >= .03: reasons.append(f"scrambles {'more' if cov[1] > cov[2] else 'less'} vs man; {opp} {dz['man_rate_rz']:.0%} man in RZ")
            if ppos in ("RB", "QB") and dz["rz_box"] is not None and lg["rz_box"]:
                f = _cap(1 + .06 * (lg["rz_box"] - dz["rz_box"]), .94, 1.06); sch_rush *= f
                if abs(dz["rz_box"] - lg["rz_box"]) >= .25:
                    reasons.append(f"{opp} RZ box {dz['rz_box']:.1f} vs league {lg['rz_box']:.1f}")
        elif opp and csv_cov and ppos in ("WR", "TE", "RB"):
            m = csv_cov["team_man"].get(opp); sp = csv_cov["splits"].get(_norm(name))
            if m is not None and sp and "man" in sp and "zone" in sp and min(sp["man"][0], sp["zone"][0]) >= 30:
                tm, tz = sp["man"][1] / sp["man"][0], sp["zone"][1] / sp["zone"][0]
                share = (sp["man"][0] * tm + sp["zone"][0] * tz) / (sp["man"][0] + sp["zone"][0])
                if share > 0:
                    sch_rec = _cap((m * tm + (1 - m) * tz) / share, .85, 1.18)
                    scheme_detail = {"opp_man_rate": m, "tprr_vs_man": round(tm, 3), "tprr_vs_zone": round(tz, 3)}

        env = 1.0
        if team in points:
            env = _cap(1 + .6 * (points[team] / LEAGUE_TEAM_POINTS - 1), .80, 1.25)
            if abs(env - 1) >= .04: reasons.append(f"{team} {'implied' if points_src == 'sportsbook' else 'projected'} team total {points[team]:.1f}")

        # V5.1 game script: env already covers volume (team total), so only the pass/run split moves here.
        gs_pass, gs_run, gs = 1.0, 1.0, None
        try:
            gs = game_script.script_for(team)
        except Exception:
            gs = None
        if gs:
            gs_pass = gs["pass_mult"] / gs["plays_mult"]
            gs_run = 1.0 if ppos == "QB" else gs["rush_mult"] / gs["plays_mult"]
            if abs(gs_pass - 1) >= .04 and ppos in ("WR", "TE", "RB"):
                reasons.append(f"game script: {gs['label']} (pass x{gs_pass:.2f})")
            elif abs(gs_run - 1) >= .04 and ppos == "RB":
                reasons.append(f"game script: {gs['label']} (run x{gs_run:.2f})")
        lam = (lam_rec * def_rec * sch_rec * (1 + .5 * (gs_pass - 1)) + lam_rush * def_rush * sch_rush * (1 + .5 * (gs_run - 1))) * env
        prob, base_prob = 1 - math.exp(-lam), 1 - math.exp(-base_lam)
        status = st["status"] if st else None
        if st and ni.is_questionable(status): reasons.insert(0, f"INJURY: {status}{' (' + st['detail'][:60] + ')' if st.get('detail') else ''}")
        proj_rec_yds = usage["rec_yds"] * yf["rec"] * sch_rec * env * gs_pass
        proj_rush_yds = usage["rush_yds"] * yf["rush"] * sch_rush * env * gs_run
        base_pts = (usage["rec_yds"] + usage["rush_yds"]) / 10 + 6 * base_lam
        proj_pts = (proj_rec_yds + proj_rush_yds) / 10 + 6 * lam
        news = ni.headlines(name) if ni.news_ok() else []
        o = odds.get(_norm(name))
        implied = _american_to_prob(o["price"]) if o else None
        dec = (1 + _f(o["price"]) / 100 if _f(o["price"]) > 0 else 1 + 100 / -_f(o["price"])) if o else None
        rows.append({
            "player": name, "short": _short(name), "player_id": pid, "team": team, "opponent": opp, "position": ppos,
            "games": n, "rz_targets_pg": round(usage["rz_tgt"], 2), "rz_carries_pg": round(usage["rz_car"], 2),
            "goal_line_carries_pg": round(usage["gl_car"], 2), "targets_pg": round(usage["tgt"], 1), "carries_pg": round(usage["car"], 1),
            "season_tds": int(tot["rec_td"] + tot["rush_td"]),
            "base_td_prob": round(base_prob, 4), "law_td_prob": round(prob, 4), "expected_tds": round(lam, 3),
            "defense_factor_rec": round(def_rec, 3), "defense_factor_rush": round(def_rush, 3),
            "scheme_factor_rec": round(sch_rec, 3), "scheme_factor_rush": round(sch_rush, 3), "environment_factor": round(env, 3),
            "law_multiplier": round(lam / base_lam, 3), "game_script": gs["label"] if gs else None, "scheme": scheme_detail, "reasons": reasons[:6],
            "rec_multiplier": round(def_rec * sch_rec * env, 3), "rush_multiplier": round(def_rush * sch_rush * env, 3),
            "fair_odds": _fair_american(prob), "book": o["book"] if o else None, "book_odds": o["price"] if o else None,
            "book_implied": round(implied, 4) if implied else None,
            "edge": round(prob - implied, 4) if implied else None, "ev": round(prob * dec - 1, 4) if dec else None,
            "proj_rec_yds": round(proj_rec_yds, 1), "proj_rush_yds": round(proj_rush_yds, 1),
            "proj_points": round(proj_pts, 1), "baseline_points": round(base_pts, 1),
            "matchup_boost": round(proj_pts / base_pts, 3) if base_pts else 1.0, "news": news,
            "injury_detail": st.get("detail") if st else None,
            "injury_status": status, "team_total": points.get(team), "team_total_source": points_src if team in points else None,
        })
    _assign_roles(rows, players, _named_qbs(_qb_starters(rank_plays, pos), names), _team_recent_games(rank_plays))
    for r in rows: r["verdict"] = _verdict(r)
    rows.sort(key=lambda r: r["law_td_prob"], reverse=True)

    games = []
    for g in slate:
        leaks = []
        for dfn, off in ((g["home"], g["away"]), (g["away"], g["home"])):
            lst = sorted(((rk, label) for (stat, cpos, label) in CATEGORIES
                          for rk in [ranks.get(dfn, {}).get((stat, cpos))] if rk and rk <= SHOW_RANK), key=lambda x: x[0])
            leaks += [{"defense": dfn, "offense": off, "rank": rk, "text": f"{dfn} D: {_ordinal(rk)} {label} allowed"} for rk, label in lst[:4]]
        # Only starters with a real red-zone role. Priced value first, then the most likely scorers the matchup helps.
        cands = [r for r in rows if r["team"] in (g["home"], g["away"]) and r["starter"]
                 and "question" not in str(r.get("injury_status") or "").lower()]
        # Good players in good matchups: rank by projected output (yards + TD chance) after the matchup,
        # preferring players whose matchup actually helps. Price is shown, not used to pick longshots.
        ranked = sorted(cands, key=lambda r: (r["matchup_boost"] < .95, -r["proj_points"] * r["matchup_boost"]))
        # Both teams can score: the top pick from each side, then the best remaining pick from either team.
        winners = [r for t in (g["away"], g["home"]) for r in [next((x for x in ranked if x["team"] == t), None)] if r]
        winners += [r for r in ranked if r not in winners][:3 - len(winners)]
        games.append({**g, "label": f"{g['away']} @ {g['home']}", "leaks": leaks,
                      "matchup_winners": [{k: r[k] for k in ("player", "short", "team", "position", "role", "law_td_prob", "fair_odds",
                                                              "book", "book_odds", "ev", "edge", "verdict", "reasons",
                                                              "proj_rec_yds", "proj_rush_yds", "proj_points", "matchup_boost", "news")} for r in winners]})
    receivers = _receiver_matchups(rows, scheme, ranks)
    rushers = _rush_matchups(rows, per_game, ranks, scheme)
    team_matchups = _team_matchups(slate, receivers, rushers, per_game, ranks)
    defenses = [{"team": t, "opponent": opp_of.get(t), "profile": _position_profile(t, ranks), "run": _run_profile(t, per_game, ranks),
                 "man_rate": round(scheme["defense"][t]["man_rate"], 3) if scheme and t in scheme["defense"] else None,
                 "blitz_rate": round(scheme["defense"][t]["blitz_rate"], 3) if scheme and t in scheme["defense"] else None,
                 "top_shells": scheme["defense"][t].get("top_shells", []) if scheme and t in scheme["defense"] else []}
                for t in sorted(opp_of)]
    return {"status": "READY", "season": rank_season, "week": week, "games": games, "players": rows,
            "receiver_matchups": receivers, "rush_matchups": rushers, "team_matchups": team_matchups, "defense_profiles": defenses, "coverage_source": "nflverse participation" if scheme else None,
            "league_td_rates": {k: {kk: round(vv, 4) for kk, vv in v.items()} for k, v in lrates.items()},
            "method": "anytime TD = 1 - exp(-expected TDs); expected TDs = red-zone usage x shrunk TD rate, "
                      "x defense leak factor (position-specific, shrunk by games), x scheme factor (man/zone, blitz, box), x team total.",
            "notes": notes + ["Uncalibrated until backtested; treat as a research ranking. EV shown only with a cached sportsbook price."],
            "odds_api_credits": 0}

def board(force=False):
    now = time.time()
    if not force and "board" in _cache and now - _cache["board"][0] < TTL:
        return _cache["board"][1]
    out = _build()
    _cache["board"] = (now, out)
    return out

def prop_adjustment(player, team, market):
    """Multiplier the prop model applies to receiving_tds / rushing_tds projections.
    Returns (1.0, None) whenever the Law of Touchdowns has nothing for this player."""
    if market not in ("receiving_tds", "rushing_tds"): return 1.0, None
    try:
        b = board()
    except Exception:
        return 1.0, None
    key = _norm(player)
    r = next((x for x in b.get("players", []) if _norm(x["player"]) == key and x["team"] == team), None)
    if not r: return 1.0, None
    m = r["rec_multiplier"] if market == "receiving_tds" else r["rush_multiplier"]
    words = ("target", "receiving", "WR", "TE", "man", "blitz", "pts") if market == "receiving_tds" else ("carries", "rushing", "box", "scrambl", "QB", "pts")
    rel = [x for x in r["reasons"] if any(w in x for w in words) and not ("receiving" in x and market == "rushing_tds")]
    why = "; ".join(rel[:2]) or "no notable matchup leak"
    return m, f"Law of TDs x{m:.2f} ({why})"


# ---------------------------------------------------------------- V5.2 defense matchup for player props
_PROP_STAT = {  # market -> (stat allowed, position or None for all pass catchers, label)
    "passing_yards": ("rec_yds", None, "passing yards"), "passing_attempts": ("targets", None, "pass attempts"),
    "passing_completions": ("targets", None, "pass attempts"), "passing_tds": ("rec_yds", None, "passing yards"),
    "passing_interceptions": ("targets", None, "pass attempts"),
    "receiving_yards": ("rec_yds", "POS", "receiving yards"), "receptions": ("targets", "POS", "targets"),
    "targets": ("targets", "POS", "targets"), "rushing_yards": ("rush_yds", "POS", "rushing yards"),
    "rushing_attempts": ("carries", "POS", "carries"),
}


def _allowed(per_game, team, stat, pos):
    row = per_game.get(team, {})
    if pos is None:
        return sum(v for (st, p), v in row.items() if st == stat and p in ("WR", "TE", "RB"))
    return row.get((stat, pos), 0.0)


def defense_matchup(opp, market, pos):
    """(multiplier, note, rank) for how much this defense gives up in this stat to this position.

    Shrunk toward 1.00 with few games; rank 1 = allows the most per game. (1.0, None, None) when unknown.
    """
    if market not in _PROP_STAT or not opp:
        return 1.0, None, None
    if "defense" not in _cache:
        try:
            board()
        except Exception:
            return 1.0, None, None
    d = _cache.get("defense")
    if not d or opp not in d["per_game"]:
        return 1.0, None, None
    stat, which, label = _PROP_STAT[market]
    pos = str(pos or "").upper()
    if which == "POS":
        if pos not in POSITIONS:
            return 1.0, None, None
        p_ = pos
    else:
        p_ = None
    vals = {t: _allowed(d["per_game"], t, stat, p_) for t in d["per_game"]}
    league = sum(vals.values()) / len(vals) if vals else 0
    if not league:
        return 1.0, None, None
    n = len(d["d_games"].get(opp, ()))
    raw = vals[opp] / league
    w = n / (n + 6)
    strength = .5 if market in ("passing_tds", "passing_interceptions") else 1.0
    m = _cap(1 + strength * w * (raw - 1), .80, 1.25)
    rank = 1 + sum(1 for v in vals.values() if v > vals[opp])
    who = f"{p_}s" if p_ else "passing offenses"
    tone = "soft" if rank <= 10 else "tough" if rank >= 23 else "average"
    return m, f"{opp} D is {tone} vs {who}: {_ordinal(rank)} {label} allowed/g (x{m:.2f})", rank


def slate_opponents():
    """{team: opponent} for the upcoming week from the nflverse schedule (cached in the board)."""
    try:
        b = board()
        out = {}
        for g in b.get("games", []):
            out[g["home"]] = g["away"]; out[g["away"]] = g["home"]
        return out
    except Exception:
        return {}
