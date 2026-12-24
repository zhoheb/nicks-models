# Bet Strength Score

The Tonight Best Bets page now sorts qualified bets by Strength Score (0–100), not raw edge alone.

Important: Strength Score is NOT predicted win probability.

Player props:
- 30% model-vs-market edge
- 20% available usage/opportunity evidence
- 15% matchup/evidence quality proxy
- 10% role/sample stability
- 10% game environment
- 10% live market quality
- 5% availability certainty
- penalties for low sample, missing usage fields, or missing live market pairs

Game spreads/totals:
- 45% model-vs-market point disagreement
- 25% football-feature completeness
- 10% availability certainty
- 10% game-environment completeness
- 10% live market quality

Tiers:
- STRONG: 80+
- MODERATE: 65–79.9
- WEAKER: below 65

The weights are explicit screening weights, not learned weights. They should later be replaced or tuned using walk-forward historical results, calibration, and CLV.
