NFL EDGE MODEL V2.7 — FOOTBALL INTELLIGENCE

Added:
- Football Intelligence tab.
- Season + last 8 + last 5 + last 3 recent-form windows.
- Separates box-score production from underlying opportunity/efficiency.
- Position-specific QB/RB/WR/TE features.
- Form x Matchup classifications: hot/favorable, hot/difficult, cold/favorable, cold/difficult.
- Game environment: expected plays, pass/rush rate, projected score, injuries, weather, pace, script.
- 'Why the Model Likes It' architecture includes supporting AND opposing evidence.
- V2.6 source preserved as legacy_v2_6_*.

No fabricated player projections were added. HOT/COLD labels and numerical edges require the historical feature store, chronological model training, and live feeds.

Next data phase:
1. Historical team/player weekly feature store.
2. Shift rolling features one game to prevent leakage.
3. Train ML/spread/team-total/prop models.
4. Connect current schedule, odds, props, injuries and weather.
5. Save pregame predictions + closing lines for Sunday paper testing.
