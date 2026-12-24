"""Merge a weekly injury/QB file into data/player_status_overrides.json without losing your own entries.
Usage: python3 backend/merge_status_overrides.py week_updates/week9_status_overrides.json"""
import json, sys
from pathlib import Path
from datetime import date

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "data" / "player_status_overrides.json"

new = json.loads(Path(sys.argv[1]).read_text())
cur = json.loads(TARGET.read_text()) if TARGET.exists() else {}
cur.pop("_example_player", None)
today = date.today().isoformat()
# drop expired dated entries so the file stays clean
cur = {k: v for k, v in cur.items() if not (isinstance(v, dict) and v.get("until") and str(v["until"]) < today)}
added = [k for k in new if not k.startswith("_")]
cur.update(new)
TARGET.write_text(json.dumps(cur, indent=2))
print(f"{len(added)} players updated in data/player_status_overrides.json")
