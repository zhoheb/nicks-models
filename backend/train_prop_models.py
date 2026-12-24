"""V6.1: train the player-prop model and show how it did, week by week, on 2026 games it had not seen.

  python3 backend/train_prop_models.py

Takes 1-3 minutes (downloads 2023-2026 nflverse stats, snap counts and play-by-play, free, no Odds API credits).
Saves data/prop_models.joblib. Re-run once a week (Tuesday, after Monday night) so it learns from the new games.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from model_config import LIVE_SEASON  # noqa: E402
import prop_sim  # noqa: E402

if __name__ == '__main__':
    print('Training the V6.1 prop model (1-3 minutes)...')
    print('"miss" = average distance between projection and what actually happened, on 2026 games the model had not seen.')
    print('"old" = the V5.9 recent-games blend for the same starters.\n')
    obj = prop_sim.train(LIVE_SEASON)
    prop_sim.save(obj)
    print(f'\nSaved {prop_sim.MODEL_FILE}. Restart the app to use it.')
