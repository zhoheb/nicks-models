import polars as pl
def player_form(df):
    if df.is_empty(): return df
    pid="player_id" if "player_id" in df.columns else "player_display_name"
    stats=[c for c in ["passing_yards","passing_tds","attempts","completions","rushing_yards","rushing_tds","carries","receptions","receiving_yards","receiving_tds","targets","target_share","air_yards_share","wopr"] if c in df.columns]
    sort=[c for c in [pid,"season","week"] if c in df.columns]
    df=df.sort(sort); ex=[]
    for c in stats:
        for w in (3,5,8): ex.append(pl.col(c).shift(1).rolling_mean(window_size=w,min_samples=1).over(pid).alias(f"{c}_l{w}"))
    return df.with_columns(ex)
def team_form(df):
    if df.is_empty() or "team" not in df.columns: return df
    stats=[c for c in ["passing_epa","rushing_epa","passing_yards","rushing_yards","passing_tds","rushing_tds","sacks_suffered","turnovers"] if c in df.columns]
    df=df.sort([c for c in ["team","season","week"] if c in df.columns]); ex=[]
    for c in stats:
        for w in (3,5,8): ex.append(pl.col(c).shift(1).rolling_mean(window_size=w,min_samples=1).over("team").alias(f"{c}_l{w}"))
    return df.with_columns(ex)
def classify_form_matchup(form_z,matchup_z):
    if form_z>=.35 and matchup_z>=.35:return "HOT_FAVORABLE"
    if form_z>=.35 and matchup_z<=-.35:return "HOT_DIFFICULT"
    if form_z<=-.35 and matchup_z>=.35:return "COLD_FAVORABLE"
    if form_z<=-.35 and matchup_z<=-.35:return "COLD_DIFFICULT"
    return "NEUTRAL"
