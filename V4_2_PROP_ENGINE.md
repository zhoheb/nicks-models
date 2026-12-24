# V4.2 Player Prop Engine

Implemented:
- Usage/opportunity fields when present in the nflverse player feed: targets, carries, route participation/routes, target/carry/snap share, air-yards share, red-zone/goal-line usage.
- Season/recent form shrinkage using last 8, last 5 and last 3, with recency weighted but not allowed to be a one-game hot-hand rule.
- QB pass-attempt context; rushing/receiving/passing markets.
- Game-script and pace adjustment from the trained football model's projected margin/total.
- Empirical player volatility with conservative market-specific SD floors.
- Current sportsbook prop lines through the existing The Odds API connector.
- No-vig market probability and model-vs-market edge.
- Balanced dashboard across passing, rushing, receiving and receptions instead of only high-volume QB passing cards.
- Evidence-quality and evidence text.

Deliberately NOT fabricated:
- True routes/snap/target share if the free feed does not contain those fields.
- Position-specific coverage grades, outside/slot defensive grades, or proprietary blocking grades.
- Automated injury/depth-chart redistribution until a reliable historical/live feed is connected.
- Claims that the prop probabilities are calibrated/predictive before walk-forward prop backtests are built.

Next validation step:
Build historical prop snapshots/lines where available and walk-forward test MAE, calibration/Brier, edge buckets, and closing-line value.
