import nflreadpy as nfl
import polars as pl

TRAIN_SEASONS=list(range(2016,2024))
VALID_SEASONS=[2024]
TEST_SEASONS=[2025]
FORWARD_SEASONS=[2026]
ALL_SEASONS=TRAIN_SEASONS+VALID_SEASONS+TEST_SEASONS+FORWARD_SEASONS
WINDOWS=(3,5,8)

def _pl(x):
    return x if isinstance(x,pl.DataFrame) else pl.from_pandas(x)

def _has(df,*cols): return all(c in df.columns for c in cols)

def _safe_mean(c, alias):
    return pl.col(c).cast(pl.Float64,strict=False).mean().alias(alias)

def build_team_game_efficiency(seasons=ALL_SEASONS):
    """Pregame-grade football efficiency ingredients from nflverse PBP.
    Pressure is a public-data proxy (QB hit/sack), not proprietary pass-rush win rate.
    Raw turnovers are tracked; turnover-worthy-play rate requires a licensed/charted feed.
    """
    pbp=_pl(nfl.load_pbp(seasons))
    needed=[c for c in ["game_id","season","week","posteam","defteam","play_type","epa","success","down",
        "yardline_100","yards_gained","pass_attempt","rush_attempt","sack","qb_hit","interception",
        "fumble_lost","fixed_drive","touchdown","field_goal_result","extra_point_result","kick_distance"] if c in pbp.columns]
    p=pbp.select(needed)
    if "play_type" in p.columns:
        p=p.filter(pl.col("play_type").is_in(["pass","run"]))
    # normalize indicator columns
    for c in ["pass_attempt","rush_attempt","sack","qb_hit","interception","fumble_lost","touchdown"]:
        if c not in p.columns: p=p.with_columns(pl.lit(0.0).alias(c))
    if "success" not in p.columns:
        p=p.with_columns((pl.col("epa")>0).cast(pl.Float64).alias("success"))
    if "down" not in p.columns:p=p.with_columns(pl.lit(None).cast(pl.Int64).alias("down"))
    if "yardline_100" not in p.columns:p=p.with_columns(pl.lit(None).cast(pl.Float64).alias("yardline_100"))
    if "yards_gained" not in p.columns:p=p.with_columns(pl.lit(0.0).alias("yards_gained"))
    if "fixed_drive" not in p.columns:p=p.with_columns(pl.lit(None).alias("fixed_drive"))

    p=p.with_columns(
        (pl.col("down")<=2).cast(pl.Float64).alias("early"),
        (pl.col("down")==3).cast(pl.Float64).alias("third"),
        (pl.col("down")==4).cast(pl.Float64).alias("fourth"),
        (pl.col("yardline_100")<=20).cast(pl.Float64).alias("redzone"),
        (((pl.col("rush_attempt")==1)&(pl.col("yards_gained")>=10)) |
         ((pl.col("pass_attempt")==1)&(pl.col("yards_gained")>=15))).cast(pl.Float64).alias("explosive"),
        ((pl.col("qb_hit")==1)|(pl.col("sack")==1)).cast(pl.Float64).alias("pressure_proxy"),
        ((pl.col("interception")==1)|(pl.col("fumble_lost")==1)).cast(pl.Float64).alias("turnover"),
    )
    # situational EPA and success become null off-situation so mean is conditional
    p=p.with_columns(
        pl.when(pl.col("early")==1).then(pl.col("epa")).alias("early_epa"),
        pl.when(pl.col("redzone")==1).then(pl.col("epa")).alias("rz_epa"),
        pl.when(pl.col("third")==1).then(pl.col("success")).alias("third_success"),
        pl.when(pl.col("fourth")==1).then(pl.col("success")).alias("fourth_success"),
        pl.when(pl.col("pass_attempt")==1).then(pl.col("epa")).alias("pass_epa"),
        pl.when(pl.col("rush_attempt")==1).then(pl.col("epa")).alias("rush_epa"),
    )
    keys=["game_id","season","week","posteam","defteam"]
    off=p.group_by(keys).agg(
        pl.col("epa").mean().alias("off_epa_play"),
        pl.col("success").mean().alias("off_success"),
        pl.col("early_epa").mean().alias("off_early_epa"),
        pl.col("rz_epa").mean().alias("off_rz_epa"),
        pl.col("third_success").mean().alias("off_third_success"),
        pl.col("fourth_success").mean().alias("off_fourth_success"),
        pl.col("pass_epa").mean().alias("off_pass_epa"),
        pl.col("rush_epa").mean().alias("off_rush_epa"),
        pl.col("explosive").mean().alias("off_explosive"),
        pl.col("pressure_proxy").mean().alias("off_pressure_allowed_proxy"),
        pl.col("turnover").mean().alias("off_turnover_play_rate"),
        pl.len().alias("off_plays"),
        pl.col("fixed_drive").n_unique().alias("off_drives"),
    ).rename({"posteam":"team","defteam":"opponent"})
    de=off.select(["game_id","season","week","team","opponent"]+[c for c in off.columns if c.startswith("off_")]).rename(
        {"team":"opponent","opponent":"team", **{c:c.replace("off_","def_") for c in off.columns if c.startswith("off_")}}
    )
    return off.join(de,on=["game_id","season","week","team","opponent"],how="left").sort(["team","season","week"])

def add_results_context(teamgames, seasons=ALL_SEASONS):
    sch=_pl(nfl.load_schedules(seasons))
    cols=[c for c in ["game_id","season","week","home_team","away_team","home_score","away_score","gameday",
                       "spread_line","total_line","roof","surface","temp","wind","home_rest","away_rest"] if c in sch.columns]
    s=sch.select(cols)
    home=s.select([c for c in cols if c not in ["away_team"]]).rename({"home_team":"team"})
    if _has(home,"home_score","away_score"): home=home.with_columns((pl.col("home_score")-pl.col("away_score")).alias("margin"))
    home=home.with_columns(pl.lit(1).alias("is_home"))
    away=s.select([c for c in cols if c not in ["home_team"]]).rename({"away_team":"team"})
    if _has(away,"home_score","away_score"): away=away.with_columns((pl.col("away_score")-pl.col("home_score")).alias("margin"))
    away=away.with_columns(pl.lit(0).alias("is_home"))
    # align rest
    if "home_rest" in home.columns: home=home.rename({"home_rest":"rest_days"})
    if "away_rest" in away.columns: away=away.rename({"away_rest":"rest_days"})
    for d in (home,away):
        pass
    context=pl.concat([home,away],how="diagonal_relaxed")
    return teamgames.join(context,on=["game_id","season","week","team"],how="left")

def add_pregame_rolls(tg):
    base=[c for c in tg.columns if c.startswith(("off_","def_")) and c not in ("off_plays","off_drives","def_plays","def_drives")]
    base += [c for c in ["margin"] if c in tg.columns]
    expr=[];grp=["team","season"]
    for c in base:
        x=pl.col(c).cast(pl.Float64,strict=False).shift(1)
        n=x.is_not_null().cast(pl.Int64).cum_sum().over(grp)
        sm=x.fill_null(0).cum_sum().over(grp)
        expr.append(pl.when(n>0).then(sm/n).alias(f"{c}_season"))
        for w in WINDOWS:
            expr.append(x.rolling_mean(w,min_samples=1).over(grp).alias(f"{c}_l{w}"))
    return tg.with_columns(expr)

def build_game_features(seasons=ALL_SEASONS):
    tg=add_pregame_rolls(add_results_context(build_team_game_efficiency(seasons),seasons))
    sch=_pl(nfl.load_schedules(seasons))
    scols=[c for c in ["game_id","season","week","gameday","gametime","home_team","away_team","home_score","away_score",
                       "spread_line","total_line","roof","surface","temp","wind","home_rest","away_rest"] if c in sch.columns]
    games=sch.select(scols)
    fcols=[c for c in tg.columns if c.endswith("_season") or any(c.endswith(f"_l{w}") for w in WINDOWS)]
    home=tg.select(["game_id","team"]+fcols).rename({"team":"home_team",**{c:f"home_{c}" for c in fcols}})
    away=tg.select(["game_id","team"]+fcols).rename({"team":"away_team",**{c:f"away_{c}" for c in fcols}})
    games=games.join(home,on=["game_id","home_team"],how="left").join(away,on=["game_id","away_team"],how="left")
    expr=[(pl.col(f"home_{c}")-pl.col(f"away_{c}")).alias(f"diff_{c}") for c in fcols]
    # context features available pregame
    if "home_rest" in games.columns and "away_rest" in games.columns: expr.append((pl.col("home_rest")-pl.col("away_rest")).alias("diff_rest"))
    if "wind" in games.columns: expr.append(pl.col("wind").cast(pl.Float64,strict=False).alias("weather_wind"))
    if "temp" in games.columns: expr.append(pl.col("temp").cast(pl.Float64,strict=False).alias("weather_temp"))
    games=games.with_columns(expr)
    if _has(games,"home_score","away_score"):
        games=games.with_columns((pl.col("home_score")-pl.col("away_score")).alias("target_margin"),
                                 (pl.col("home_score")+pl.col("away_score")).alias("target_total"))
    return games.sort(["season","week","gameday"])

def split_frames(df):
    return {"train":df.filter(pl.col("season").is_in(TRAIN_SEASONS)),
            "validation":df.filter(pl.col("season").is_in(VALID_SEASONS)),
            "test":df.filter(pl.col("season").is_in(TEST_SEASONS)),
            "forward":df.filter(pl.col("season").is_in(FORWARD_SEASONS))}
