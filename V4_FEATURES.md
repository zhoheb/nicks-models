# NFL Edge V4 Efficiency Engine

Integrated from public nflverse/nflreadpy data:
- Offensive and defensive EPA/play
- Pass and rush EPA
- Success rate
- Early-down EPA
- Red-zone EPA
- Third- and fourth-down success/conversion proxy
- Explosive-play rate (10+ rush / 15+ pass)
- Pressure proxy using QB hits/sacks
- Raw turnover-play rate
- Point differential / margin
- Home/road context
- Rest differential
- Weather temperature/wind where nflverse schedule data supplies it
- Plays and drives, usable for pace/total modeling
- Rolling pregame windows: season, last 3, last 5, last 8
- Chronological train 2016-23 / validate 2024 / test 2025 / forward 2026

Important limitations:
- True turnover-worthy-play rate is not in the free nflverse feed.
- Proprietary pass-block/pass-rush win rate is not in the free nflverse feed.
  V4 uses QB hit/sack pressure proxies instead.
- Opponent-adjusted efficiency/SOS, kicking-range model, venue scoring priors,
  recent matchup-history features, and full live injury automation should be added
  only after their historical leakage-safe implementations are validated.
- Recent matchup history should be tested, not assumed predictive.
