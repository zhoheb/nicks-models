"""Live injury report + recent player news (V4.9.2).

Sources, in order of priority:
  1. data/player_status_overrides.json  -> your own calls, e.g. {"Puka Nacua": "Out", "Josh Jacobs": "Active"}
  2. ESPN's public NFL injury report (free, no key)
  3. nflverse injury report (often empty or late in-season)
Recent headlines come from ESPN's public NFL news feed. Nothing here spends Odds API credits.
"""
import json, re, time, urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OVERRIDES = ROOT / "data" / "player_status_overrides.json"
ESPN_INJURIES = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/injuries"
ESPN_NEWS = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/news?limit=150"
TTL = 900
_cache = {}
# ESPN abbreviations that differ from nflverse
ESPN_TEAM = {"WSH": "WAS", "LAR": "LA", "JAC": "JAX"}


def norm(name):
    s = re.sub(r"[^a-z ]", "", str(name or "").lower().replace("-", " ").replace(".", ""))
    return " ".join(w for w in s.split() if w not in ("jr", "sr", "ii", "iii", "iv", "v"))


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 NFL-Edge/4.9"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())


def _cached(key, fn):
    now = time.time()
    if key in _cache and now - _cache[key][0] < TTL: return _cache[key][1]
    try:
        val = fn()
    except Exception as e:
        val = {"error": str(e)[:160]}
    _cache[key] = (now, val)
    return val


def _team_abbr(team_obj, full_name_map):
    ab = (team_obj or {}).get("abbreviation")
    if ab: return ESPN_TEAM.get(ab, ab)
    return full_name_map.get((team_obj or {}).get("displayName"))


def _espn_injuries():
    try:
        import best_bets
        full = {v: k for k, v in best_bets.TEAM.items() if k != "LAR"}
    except Exception:
        full = {}
    data = _get(ESPN_INJURIES)
    out = {}
    for t in data.get("injuries", []):
        team_default = full.get(t.get("displayName"))
        for i in t.get("injuries", []):
            a = i.get("athlete") or {}
            name = a.get("displayName") or a.get("fullName")
            if not name: continue
            status = i.get("status") or (i.get("type") or {}).get("description") or ""
            team = _team_abbr(a.get("team"), full) or team_default
            out[norm(name)] = {"player": name, "team": team, "status": str(status).title(),
                               "detail": i.get("shortComment") or i.get("longComment") or "",
                               "updated": i.get("date"), "source": "ESPN"}
    return {"rows": out}


def _espn_news():
    data = _get(ESPN_NEWS)
    cutoff = datetime.now(timezone.utc) - timedelta(days=4)
    items = []
    for a in data.get("articles", []):
        try:
            pub = datetime.fromisoformat(str(a.get("published")).replace("Z", "+00:00"))
        except ValueError:
            pub = None
        if pub and pub < cutoff: continue
        names = [c.get("description") for c in a.get("categories", []) if c.get("type") == "athlete" and c.get("description")]
        items.append({"headline": a.get("headline") or "", "description": a.get("description") or "",
                      "published": a.get("published"), "athletes": [norm(n) for n in names]})
    return {"rows": items}


def _overrides():
    if not OVERRIDES.exists(): return {}
    try:
        raw = json.loads(OVERRIDES.read_text())
    except Exception:
        return {}
    today = datetime.now().date().isoformat(); out = {}
    for k, v in raw.items():
        if str(k).startswith("_"): continue
        if isinstance(v, dict):  # {"status": "Out", "until": "2026-11-09", "note": "..."}
            if v.get("until") and str(v["until"]) < today: continue
            st, note = v.get("status", ""), v.get("note") or "your manual override"
        else:
            st, note = v, "your manual override"
        out[norm(k)] = {"player": k, "status": str(st).title(), "detail": note, "source": "override"}
    return out


MOVES = ROOT / "data" / "roster_moves.json"


def roster_moves():
    """V5.4: data/roster_moves.json {"Josh Downs": "KC"} -> players traded/signed since their last game."""
    if not MOVES.exists(): return {}
    try:
        raw = json.loads(MOVES.read_text())
    except Exception:
        return {}
    return {norm(k): str(v).upper() for k, v in raw.items() if not str(k).startswith("_") and v}


def report():
    """{normalized name: {player, team, status, detail, source}} plus status notes."""
    notes, rows = [], {}
    nv = _cached("nflverse", lambda: {"rows": _nflverse()})
    rows.update(nv.get("rows") or {})
    espn = _cached("espn_inj", _espn_injuries)
    if espn.get("error"): notes.append("ESPN injury report could not be reached right now.")
    else:
        rows.update(espn.get("rows") or {})
        notes.append(f"Injury report: ESPN, {len(espn.get('rows') or {})} players listed.")
    ov = _overrides()
    if ov:
        rows.update(ov); notes.append(f"{len(ov)} manual status override(s) applied.")
    return rows, notes


def _nflverse():
    try:
        import context_overlay
        x = context_overlay._injuries()
    except Exception:
        return {}
    if x is None or x.is_empty(): return {}
    out = {}
    namec = next((c for c in ("full_name", "player_name", "name") if c in x.columns), None)
    teamc = next((c for c in ("team", "team_abbr", "club") if c in x.columns), None)
    if not namec: return {}
    latest = {}  # V5.3: only each team's most recent report week
    if teamc and "week" in x.columns:
        for r in x.select([teamc, "week"]).to_dicts():
            latest[r[teamc]] = max(latest.get(r[teamc], 0), r["week"] or 0)
    for r in x.to_dicts():
        if latest and r.get("week") != latest.get(r.get(teamc)): continue
        st = r.get("report_status") or r.get("status") or ""
        if not st: continue
        out[norm(r[namec])] = {"player": r[namec], "team": r.get(teamc), "status": str(st).title(),
                               "detail": r.get("report_primary_injury") or "", "source": "nflverse"}
    return out


def headlines(name, limit=2):
    news = _cached("espn_news", _espn_news)
    key = norm(name); last = key.split()[-1] if key else ""
    hits = []
    for a in news.get("rows") or []:
        text = f"{a['headline']} {a['description']}".lower()
        if key in a["athletes"] or (key and key in norm(text)):
            hits.append(a["headline"])
        if len(hits) >= limit: break
    return hits


def news_ok():
    return not _cached("espn_news", _espn_news).get("error")


def is_out(status):
    s = str(status or "").lower().strip()
    return s in ("ir", "o", "d") or any(k in s for k in ("out", "injured reserve", "pup", "nfi", "suspend", "doubtful", "inactive"))


def is_questionable(status):
    s = str(status or "").lower().strip()
    return s == "q" or "question" in s or "game-time" in s or "game time" in s
