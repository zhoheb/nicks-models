from datetime import datetime,timezone
import nflreadpy as nfl
from features import player_form,team_form
_cache={}
def cached(k,fn,ttl=300):
    now=datetime.now(timezone.utc).timestamp()
    if k in _cache and now-_cache[k][0]<ttl:return _cache[k][1]
    v=fn();_cache[k]=(now,v);return v
def season():return nfl.get_current_season()
def schedule():
    s=season();df=cached(("sch",s),lambda:nfl.load_schedules(s))
    cols=[c for c in ["season","week","game_type","gameday","gametime","away_team","home_team","away_score","home_score","game_id"] if c in df.columns]
    return df.select(cols).to_dicts()
def player_trends():
    s=season();df=cached(("p",s),lambda:nfl.load_player_stats(s,summary_level="week"));o=player_form(df)
    pid="player_id" if "player_id" in o.columns else "player_display_name"
    keep=[c for c in ["season","week",pid,"player_display_name","position","recent_team","passing_yards_l3","passing_yards_l5","passing_yards_l8","rushing_yards_l3","rushing_yards_l5","rushing_yards_l8","receiving_yards_l3","receiving_yards_l5","receiving_yards_l8","receptions_l3","targets_l3","carries_l3"] if c in o.columns]
    return o.sort("week").group_by(pid).tail(1).select(keep).to_dicts()
def team_trends():
    s=season();df=cached(("t",s),lambda:nfl.load_team_stats(s,summary_level="week"));o=team_form(df)
    keep=[c for c in o.columns if c in ["season","week","team"] or c.endswith(("_l3","_l5","_l8"))]
    return o.sort("week").group_by("team").tail(1).select(keep).to_dicts()
