# V4.5 Player Props Fallback
The Player Props page no longer has to go blank when The Odds API is unauthorized.
Priority:
1. Live FanDuel event props from The Odds API.
2. Local verified fallback rows from data/tonight_props_fallback.json.
The fallback is explicitly labeled FALLBACK and is never presented as a live FanDuel feed.
POST /api/manual-props can update fallback rows locally.
