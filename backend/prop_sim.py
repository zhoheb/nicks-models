"""V6.1 trained player-prop model + 10,000-run outcome simulation (Zach, 2026-12-09).

One gradient-boosting model per market (scikit-learn HistGradientBoosting, Poisson loss so it
handles skewed yardage), trained on 2023-now starters only. Every feature is known BEFORE the game:
  role:        snap share (last 3 / last 5), target share, air-yards share, RB carry share,
               red-zone share, opportunities (targets / carries / attempts) last 3 / last 5
  production:  stat in his last 3 / last 5 NORMAL-ROLE games, season to date, last season,
               yards per opportunity this season
  matchup:     what this defense allowed to his position (vs league), its pressure rate
  script/env:  his team's spread and the game total, home/away, days of rest, outdoors, wind, temperature,
               team pace (plays/game)
The spread of outcomes comes from the model's own walk-forward misses (actual / predicted) at the same
projection level, so P(over any line) = share of 10,000 simulated games that clear it.

  python3 backend/train_prop_models.py         train (about 1-3 minutes), saves data/prop_models.joblib
  python3 backend/train_prop_models.py --test  also prints the week-by-week 2026 backtest
"""
import math
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
MODEL_FILE = ROOT / "data" / "prop_models.joblib"
FIRST_SEASON = 2023
N_SIMS = 10000

# market -> (stat column, opportunity column, positions)
MARKETS = {
    "passing_yards": ("passing_yards", "attempts", ("QB",)),
    "passing_attempts": ("attempts", "attempts", ("QB",)),
    "passing_completions": ("completions", "attempts", ("QB",)),
    "rushing_yards": ("rushing_yards", "carries", ("RB", "QB")),
    "rushing_attempts": ("carries", "carries", ("RB", "QB")),
    "receptions": ("receptions", "targets", ("WR", "TE", "RB")),
    "receiving_yards": ("receiving_yards", "targets", ("WR", "TE", "RB")),
}
SNAP_MIN = {"WR": .65, "TE": .60, "RB": .45, "QB": .80}
POS_CODE = {"QB": 0, "RB": 1, "WR": 2, "TE": 3}
_cache = {}


def _norm(n):
    try:
        import news_injuries as ni
        return ni.norm(n)
    except Exception:
        import re
        s = re.sub(r"[^a-z ]", "", str(n or "").lower().replace("-", " ").replace(".", ""))
        return " ".join(w for w in s.split() if w not in ("jr", "sr", "ii", "iii", "iv", "v"))


# ------------------------------------------------------------------ frame
def build_frame(last_season, with_future=True, first_season=FIRST_SEASON):
    """One row per player-game (plus one row per player for his team's next game), with pre-game features."""
    import nflreadpy as nfl
    import polars as pl
    seasons = list(range(first_season, last_season + 1))
    snaps = nfl.load_snap_counts(seasons)
    snaps = snaps if isinstance(snaps, pl.DataFrame) else pl.from_pandas(snaps)
    snaps = (snaps.filter((pl.col("game_type") == "REG") & pl.col("position").is_in(list(POS_CODE)) & (pl.col("offense_snaps") > 0))
             .with_columns(pl.col("player").map_elements(_norm, return_dtype=pl.Utf8).alias("k"))
             .select(["season", "week", "team", "game_id", "k", "player", "pfr_player_id", "position", "offense_snaps", "offense_pct"]))
    team_plays = (snaps.group_by(["season", "week", "team"])          # the QB/linemen play every snap
                  .agg(pl.col("offense_snaps").max().cast(pl.Float64).alias("team_plays")))
    ws = nfl.load_player_stats(seasons, summary_level="week")
    ws = ws if isinstance(ws, pl.DataFrame) else pl.from_pandas(ws)
    ws = ws.filter(pl.col("season_type") == "REG")
    stat_cols = ["attempts", "completions", "passing_yards", "carries", "rushing_yards", "targets", "receptions",
                 "receiving_yards", "target_share", "air_yards_share", "sacks_suffered"]
    st = (ws.with_columns(pl.col("player_display_name").map_elements(_norm, return_dtype=pl.Utf8).alias("k"))
          .select(["season", "week", "team", "k", "player_id", "opponent_team"] + stat_cols))
    st = st.unique(subset=["season", "week", "team", "k"], keep="first")
    df = snaps.join(st, on=["season", "week", "team", "k"], how="left")
    for c in ["attempts", "completions", "passing_yards", "carries", "rushing_yards", "targets", "receptions",
              "receiving_yards", "target_share", "air_yards_share", "sacks_suffered"]:
        df = df.with_columns(pl.col(c).cast(pl.Float64).fill_null(0.0))

    # team context per game
    rb_car = (df.filter(pl.col("position") == "RB").group_by(["season", "week", "team"])
              .agg(pl.col("carries").sum().alias("team_rb_carries")))
    df = df.join(rb_car, on=["season", "week", "team"], how="left").join(team_plays, on=["season", "week", "team"], how="left")
    df = df.with_columns((pl.col("carries") / pl.col("team_rb_carries").fill_null(0).clip(1, None)).alias("carry_share"))

    # red zone looks (targets + carries inside the 20) per player-game, from play-by-play
    try:
        pbp = nfl.load_pbp(seasons)
        pbp = pbp if isinstance(pbp, pl.DataFrame) else pl.from_pandas(pbp)
        pbp = pbp.filter((pl.col("season_type") == "REG") & (pl.col("yardline_100") <= 20) & pl.col("play_type").is_in(["pass", "run"]))
        pbp = pbp.with_columns(pl.coalesce(["receiver_player_id", "rusher_player_id"]).alias("player_id"))
        tot = pbp.group_by(["season", "week", "posteam"]).agg(pl.len().alias("rz_team")).rename({"posteam": "team"})
        mine = pbp.group_by(["season", "week", "posteam", "player_id"]).agg(pl.len().alias("rz_me")).rename({"posteam": "team"})
        df = df.join(mine, on=["season", "week", "team", "player_id"], how="left").join(tot, on=["season", "week", "team"], how="left")
        df = df.with_columns((pl.col("rz_me").fill_null(0) / pl.col("rz_team").fill_null(0).clip(1, None)).alias("rz_share"))
    except Exception:
        df = df.with_columns(pl.lit(None, dtype=pl.Float64).alias("rz_share"))

    sched = nfl.load_schedules(seasons)
    sched = sched if isinstance(sched, pl.DataFrame) else pl.from_pandas(sched)
    sched = sched.filter(pl.col("game_type") == "REG")
    side = []
    for r in sched.iter_rows(named=True):
        outdoor = 1.0 if str(r.get("roof") or "").lower() in ("outdoors", "open") else 0.0
        for team, opp, home in ((r["home_team"], r["away_team"], 1.0), (r["away_team"], r["home_team"], 0.0)):
            sp = r.get("spread_line")
            side.append({"season": r["season"], "week": r["week"], "team": team, "opp": opp, "home": home,
                         "spread": None if sp is None else (sp if home else -sp), "total": r.get("total_line"),
                         "rest": r.get("home_rest") if home else r.get("away_rest"), "outdoor": outdoor,
                         "wind": r.get("wind") if outdoor else 0.0, "temp": r.get("temp") if outdoor else 70.0,
                         "played": r.get("home_score") is not None, "gameday": r.get("gameday")})
    side = pl.DataFrame(side, infer_schema_length=None).with_columns(
        [pl.col(c).cast(pl.Float64) for c in ("spread", "total", "rest", "wind", "temp")])
    df = df.join(side.drop(["played", "gameday"]), on=["season", "week", "team"], how="left")

    if with_future:
        df = _add_future(df, side, last_season)
    else:
        df = df.with_columns(pl.lit(False).alias("is_future"))

    # team pace: offensive plays per game, last 5 games before this one
    pace = team_plays.sort(["team", "season", "week"]).with_columns(
        pl.col("team_plays").shift(1).rolling_mean(5, min_samples=1).over("team").alias("pace_l5"))
    pace_now = pace.group_by("team").agg(pl.col("team_plays").tail(5).mean().alias("pace_now"))
    df = df.join(pace.select(["season", "week", "team", "pace_l5"]), on=["season", "week", "team"], how="left")
    df = df.join(pace_now, on="team", how="left").with_columns(
        pl.when(pl.col("is_future")).then(pl.col("pace_now")).otherwise(pl.col("pace_l5")).alias("pace_l5")).drop("pace_now")

    # defense: stat allowed to each position group per game (vs league), pressure rate
    allow = (df.filter(pl.col("is_future").not_()).group_by(["season", "week", "opp", "position"])
             .agg([pl.col(c).sum().alias("a_" + c) for c in ("passing_yards", "attempts", "completions", "rushing_yards",
                                                             "carries", "receptions", "receiving_yards", "targets")]))
    allow = allow.sort(["opp", "position", "season", "week"])
    a_cols = [c for c in allow.columns if c.startswith("a_")]
    allow = allow.with_columns([pl.col(c).shift(1).rolling_mean(8, min_samples=2).over(["opp", "position"]).alias(c + "_r")
                                for c in a_cols])
    lg = allow.group_by(["season", "position"]).agg([pl.col(c).mean().alias(c + "_lg") for c in a_cols])
    allow = allow.join(lg, on=["season", "position"], how="left").with_columns(
        [(pl.col(c + "_r") / pl.col(c + "_lg")).alias("def_" + c[2:]) for c in a_cols])
    # each defense's NEXT game uses everything up to its last game: shift is per-defense, so add future keys
    df = df.join(allow.select(["season", "week", "opp", "position"] + ["def_" + c[2:] for c in a_cols]),
                 on=["season", "week", "opp", "position"], how="left")
    df = _carry_def_forward(df, ["def_" + c[2:] for c in a_cols])

    press = ws.group_by(["season", "week", "team"]).agg(
        (pl.col("def_sacks").fill_null(0) + pl.col("def_qb_hits").fill_null(0)).sum().alias("heat"))
    drops = (ws.filter(pl.col("position") == "QB").group_by(["season", "week", "opponent_team"])
             .agg((pl.col("attempts").fill_null(0) + pl.col("sacks_suffered").fill_null(0)).sum().alias("drops"))
             .rename({"opponent_team": "team"}))
    press = press.join(drops, on=["season", "week", "team"], how="left").sort(["team", "season", "week"])
    press = press.with_columns((pl.col("heat").shift(1).rolling_sum(8, min_samples=2).over("team") /
                                pl.col("drops").shift(1).rolling_sum(8, min_samples=2).over("team")).alias("opp_pressure"))
    press_last = press.sort(["season", "week"]).group_by("team").agg(
        ((pl.col("heat").tail(8).sum()) / pl.col("drops").tail(8).sum()).alias("p_last"))
    df = df.join(press.select(["season", "week", "team", "opp_pressure"]).rename({"team": "opp"}),
                 on=["season", "week", "opp"], how="left")
    df = df.join(press_last.rename({"team": "opp"}), on="opp", how="left").with_columns(
        pl.when(pl.col("is_future")).then(pl.col("p_last")).otherwise(pl.col("opp_pressure")).alias("opp_pressure")).drop("p_last")

    # player history features (all shifted: only games BEFORE this one)
    df = df.sort(["pfr_player_id", "season", "week"])
    g = ["pfr_player_id"]
    gs = ["pfr_player_id", "season"]
    df = df.with_columns([
        pl.col("offense_pct").shift(1).rolling_mean(3, min_samples=1).over(g).alias("snap_l3"),
        pl.col("offense_pct").shift(1).rolling_mean(5, min_samples=1).over(g).alias("snap_l5"),
        pl.col("target_share").shift(1).rolling_mean(5, min_samples=1).over(g).alias("tshare_l5"),
        pl.col("air_yards_share").shift(1).rolling_mean(5, min_samples=1).over(g).alias("ayshare_l5"),
        pl.col("carry_share").shift(1).rolling_mean(3, min_samples=1).over(g).alias("cshare_l3"),
        pl.col("rz_share").shift(1).rolling_mean(5, min_samples=1).over(g).alias("rz_l5"),
        (pl.col("week").cum_count().over(gs) - 1).alias("games_szn"),
    ])
    # normal-role games only: snap share within 75% of his recent (last-3) role
    df = df.with_columns((pl.col("offense_pct") >= .75 * pl.col("snap_l3").fill_null(0)).alias("normal"))
    feats = []
    for mk, (stat, opp_col, _) in MARKETS.items():
        for c in {stat, opp_col}:
            if f"{c}_l5" in feats:
                continue
            masked = pl.when(pl.col("normal")).then(pl.col(c)).otherwise(None)
            df = df.with_columns([
                masked.shift(1).rolling_mean(3, min_samples=1).over(g).alias(f"{c}_l3"),
                masked.shift(1).rolling_mean(5, min_samples=1).over(g).alias(f"{c}_l5"),
                pl.col(c).shift(1).cum_sum().over(gs).alias(f"{c}_csum"),
                # V5.9-style blend over his last 8 games (no role filter), kept for the backtest comparison
                (.45 * pl.col(c).shift(1).rolling_mean(3, min_samples=1).over(g)
                 + .30 * pl.col(c).shift(1).rolling_mean(5, min_samples=1).over(g)
                 + .25 * pl.col(c).shift(1).rolling_mean(8, min_samples=1).over(g)).alias(f"{c}_old"),
            ])
            feats += [f"{c}_l3", f"{c}_l5"]
    prev = (df.filter(pl.col("is_future").not_()).group_by(["pfr_player_id", "season"])
            .agg([pl.col(c).mean().alias(f"{c}_prev") for c in
                  {s for s, _, _ in MARKETS.values()} | {o for _, o, _ in MARKETS.values()}])
            .with_columns((pl.col("season") + 1).alias("season")))
    df = df.join(prev, on=["pfr_player_id", "season"], how="left")
    df = df.with_columns(pl.col("position").replace_strict(POS_CODE, default=4).alias("pos_code"))
    return df


def _add_future(df, side, last_season):
    """A row for each player's team's next unplayed game (stats empty), so shifted features describe 'now'."""
    import polars as pl
    nxt = (side.filter((pl.col("season") == last_season) & pl.col("played").not_()).sort("week")
           .group_by("team").first())
    last = (df.filter(pl.col("season") == last_season).sort("week").group_by("pfr_player_id").last()
            .select(["pfr_player_id", "k", "player", "position", "team", "player_id"]))
    fut = last.join(nxt.drop("played"), on="team", how="inner")
    fut = fut.with_columns(pl.lit(True).alias("is_future"))
    df = df.with_columns(pl.lit(False).alias("is_future"))
    fut = fut.select([c for c in df.columns if c in fut.columns])
    return pl.concat([df, fut], how="diagonal_relaxed")


def _carry_def_forward(df, cols):
    """Future rows: use the defense's most recent rolling value (its last game's pre-game value is one game stale)."""
    import polars as pl
    past = df.filter(pl.col("is_future").not_()).sort(["season", "week"])
    last = past.group_by(["opp", "position"]).agg([pl.col(c).drop_nulls().last().alias(c + "_x") for c in cols])
    df = df.join(last, on=["opp", "position"], how="left")
    return df.with_columns([pl.when(pl.col("is_future")).then(pl.col(c + "_x")).otherwise(pl.col(c)).alias(c) for c in cols]
                           ).drop([c + "_x" for c in cols])


def features(mk):
    stat, opp, _ = MARKETS[mk]
    dstat = {"passing_yards": "passing_yards", "passing_attempts": "attempts", "passing_completions": "completions",
             "rushing_yards": "rushing_yards", "rushing_attempts": "carries", "receptions": "receptions",
             "receiving_yards": "receiving_yards"}[mk]
    f = [f"{stat}_l3", f"{stat}_l5", f"{stat}_prev", f"{opp}_l3", f"{opp}_l5", f"{opp}_prev", "eff_szn", "szn_avg",
         "snap_l3", "snap_l5", "tshare_l5", "ayshare_l5", "cshare_l3", "rz_l5", "games_szn",
         f"def_{dstat}", "opp_pressure", "spread", "total", "home", "rest", "outdoor", "wind", "temp", "pace_l5", "pos_code"]
    return list(dict.fromkeys(f))


def _xy(df, mk):
    import polars as pl
    stat, opp, poss = MARKETS[mk]
    d = df.filter(pl.col("position").is_in(list(poss)))
    d = d.with_columns([
        (pl.col(f"{stat}_csum") / pl.col(f"{opp}_csum").clip(1, None)).alias("eff_szn"),
        (pl.col(f"{stat}_csum") / pl.col("games_szn").clip(1, None)).alias("szn_avg"),
    ])
    need = pl.col("position").replace_strict(SNAP_MIN, default=.6, return_dtype=pl.Float64)
    # starters only (same rule as the live filter), at least 3 earlier games this season
    d = d.filter((pl.col("snap_l3") >= need) & (pl.col("games_szn") >= 3))
    if mk.startswith("rushing"):
        d = d.filter((pl.col("position") == "QB") | (pl.col("cshare_l3") >= .40))
    f = features(mk)
    X = d.select([pl.col(c).cast(pl.Float64) for c in f]).to_numpy()
    y = d[stat].cast(pl.Float64).to_numpy()
    return d, X, y


def _fit(X, y):
    from sklearn.ensemble import HistGradientBoostingRegressor
    m = HistGradientBoostingRegressor(loss="poisson", learning_rate=.05, max_iter=250, max_leaf_nodes=15,
                                      min_samples_leaf=40, l2_regularization=1.0, random_state=7)
    m.fit(X, np.clip(y, 0, None))  # a few runs lose yards; the model needs 0+
    return m


def _ratio_bins(pred, actual, nbins=4):
    """Walk-forward misses as actual/predicted, grouped by projection size (bigger projections miss less, relatively)."""
    ok = pred > 0
    pred, actual = pred[ok], actual[ok]
    edges = np.quantile(pred, np.linspace(0, 1, nbins + 1)[1:-1]) if len(pred) >= 200 else np.array([])
    idx = np.searchsorted(edges, pred)
    return {"edges": edges.tolist(), "ratios": [(actual[idx == i] / pred[idx == i]).tolist() for i in range(len(edges) + 1)]}


def train(last_season, test=True, log=print):
    """Walk-forward backtest on this season (each week predicted only from earlier games), then fit on everything."""
    import polars as pl
    t0 = time.time()
    df = build_frame(last_season, with_future=False)
    log(f"built {df.height} player-games {FIRST_SEASON}-{last_season} in {time.time() - t0:.0f}s")
    out = {"models": {}, "dist": {}, "report": {}, "trained_at": time.strftime("%Y-%m-%d %H:%M"), "season": last_season}
    weeks = sorted(df.filter(pl.col("season") == last_season)["week"].unique().to_list())
    for mk in MARKETS:
        d, X, y = _xy(df, mk)
        szn, wk = d["season"].to_numpy(), d["week"].to_numpy()
        stat = MARKETS[mk][0]
        old = d[f"{stat}_old"].to_numpy()
        preds, acts, olds, w_rows = [], [], [], []
        # walk-forward: prior seasons get 2-fold out-of-sample predictions; this season week by week
        for s in sorted(set(szn)):
            if s == last_season:
                continue
            tr, te = (szn != s) & (szn != last_season), szn == s   # leave-one-season-out (spread of misses only)
            if tr.sum() < 300:
                continue
            m = _fit(X[tr], y[tr]); preds.append(m.predict(X[te])); acts.append(y[te]); olds.append(old[te])
            w_rows.append(np.full(te.sum(), 0))
        for w in weeks:
            if w < 4:
                continue
            tr = (szn < last_season) | ((szn == last_season) & (wk < w))
            te = (szn == last_season) & (wk == w)
            if te.sum() == 0:
                continue
            m = _fit(X[tr], y[tr]); preds.append(m.predict(X[te])); acts.append(y[te]); olds.append(old[te])
            w_rows.append(np.full(te.sum(), w))
        P, A, O, W = (np.concatenate(v) for v in (preds, acts, olds, w_rows))
        out["dist"][mk] = _ratio_bins(P, A)
        cur = W > 0
        prior = _ratio_bins(P[~cur], A[~cur])   # spread learned from earlier seasons only, tested on this one
        rep = {"rows_this_season": int(cur.sum()), "mae_new": float(np.mean(np.abs(P[cur] - A[cur]))),
               "mae_old": float(np.nanmean(np.abs(O[cur] - A[cur]))), "avg_actual": float(A[cur].mean())}
        # calibration of the simulated distribution: how often the actual landed under each percentile
        cov = {}
        bins = np.searchsorted(np.array(prior["edges"]), P[cur])
        for q in (.25, .5, .75):
            qr = np.array([np.quantile(prior["ratios"][min(b, len(prior["ratios"]) - 1)], q) for b in bins])
            cov[q] = float(np.mean(A[cur] <= P[cur] * qr))
        rep["coverage"] = cov
        # how much to trust the new model vs the old blend in this market (picked on this season's backtest)
        okk = cur & ~np.isnan(O)
        mix = {w: float(np.mean(np.abs(w * P[okk] + (1 - w) * O[okk] - A[okk]))) for w in (0, .25, .5, .75, 1)}
        rep["blend"] = min(mix, key=mix.get)
        rep["mae_blend"] = mix[rep["blend"]]
        rep["gain_pct"] = 100 * (rep["mae_old"] - rep["mae_blend"]) / rep["mae_old"]
        out["report"][mk] = rep
        out["models"][mk] = _fit(X, y)
        if test:
            log(f"{mk:20s} rows {cur.sum():4d}  avg {rep['avg_actual']:6.1f}  miss new {rep['mae_new']:6.2f} vs old {rep['mae_old']:6.2f}"
                f"  ({100 * (rep['mae_old'] - rep['mae_new']) / rep['mae_old']:+.1f}% better)  actual under 25/50/75th pct: "
                f"{cov[.25]:.0%}/{cov[.5]:.0%}/{cov[.75]:.0%}  -> use {rep['blend']:.0%} new model ({rep['gain_pct']:+.1f}%)")
    return out


def save(obj):
    import joblib
    MODEL_FILE.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(obj, MODEL_FILE)


def load():
    hit = _cache.get("models")
    if hit and hit[0] == (MODEL_FILE.stat().st_mtime if MODEL_FILE.exists() else 0):
        return hit[1]
    if not MODEL_FILE.exists():
        return None
    import joblib
    obj = joblib.load(MODEL_FILE)
    _cache["models"] = (MODEL_FILE.stat().st_mtime, obj)
    return obj


def quantiles(mk, pred, dist=None, qs=None, n=N_SIMS):
    """Simulate n games: projection x a randomly drawn walk-forward miss ratio at this projection level."""
    dist = dist or (load() or {}).get("dist", {}).get(mk)
    if not dist or pred is None or pred <= 0:
        return None
    i = int(np.searchsorted(np.array(dist["edges"]), pred))
    ratios = np.array(dist["ratios"][min(i, len(dist["ratios"]) - 1)])
    import zlib
    rng = np.random.default_rng(zlib.crc32(f"{mk}{pred:.2f}".encode()))
    sims = pred * rng.choice(ratios, size=n, replace=True)
    if mk in ("passing_attempts", "passing_completions", "rushing_attempts", "receptions"):
        sims = np.round(sims)
    qs = qs if qs is not None else np.linspace(0, 1, 101)
    return np.quantile(sims, qs).tolist()


def prob_over(q101, line):
    """P(stat > line) from the 101 simulated percentiles (linear between percentiles)."""
    if not q101:
        return None
    q = np.array(q101)
    if line < q[0]:
        return 1.0
    if line >= q[-1]:
        return 0.0
    # fraction of the distribution at or below the line
    below = np.interp(line, q, np.linspace(0, 1, len(q)))
    # integer stats: "over 4.5" = 5+; the interpolation above already treats ties correctly for .5 lines
    return float(min(.99, max(.01, 1 - below)))


def upcoming(last_season):
    """{(norm name, team, market): model projection} for every starter's next game. Cached 3 hours."""
    hit = _cache.get("upcoming")
    if hit and time.time() - hit[0] < 3 * 3600:
        return hit[1]
    models = load()
    if not models:
        return {}
    import polars as pl
    df = build_frame(last_season, with_future=True, first_season=last_season - 1)
    fut = df.filter(pl.col("is_future"))
    out = {}
    for mk, m in models["models"].items():
        stat, opp, poss = MARKETS[mk]
        d = fut.filter(pl.col("position").is_in(list(poss))).with_columns([
            (pl.col(f"{stat}_csum") / pl.col(f"{opp}_csum").clip(1, None)).alias("eff_szn"),
            (pl.col(f"{stat}_csum") / pl.col("games_szn").clip(1, None)).alias("szn_avg")])
        if d.is_empty():
            continue
        X = d.select([pl.col(c).cast(pl.Float64) for c in features(mk)]).to_numpy()
        for r, p in zip(d.select(["k", "team"]).iter_rows(), m.predict(X)):
            out[(r[0], r[1], mk)] = float(p)
    _cache["upcoming"] = (time.time(), out)
    return out
