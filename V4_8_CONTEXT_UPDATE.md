# V4.8 Context Update
Adds a non-blocking context overlay to the working V4.8 model.

- Rest/bye: V4.8 already trains on `diff_rest`; dashboard now explicitly reports bye/extended rest.
- Recent record: last-five W/L context gets a deliberately small, capped adjustment. Core EPA/recent-form features remain primary.
- Primetime: only used for primetime games; historical team primetime record is heavily shrunk for small samples and capped.
- Injuries: best-effort nflverse injury feed if the installed nflreadpy exposes `load_injuries`; positional/status point values are conservative and capped. If the feed is unavailable, predictions still load and say injury feed unavailable.
- Manual `availability_overrides.json` still works after the automatic context overlay.
- Dashboard exposes base spread, context adjustment, and reasons.

This overlay is intentionally separate from the historically trained V4.8 coefficients so it can be audited. Injury point values are heuristic, not claimed as backtested coefficients.
