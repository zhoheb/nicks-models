# NFL Edge V4.8 — Games + Receipts

## Games
The Games tab now leads with:
- matchup/date/time
- MODEL PICK (official ML bet or NO ML BET)
- projected score
- projected winner and probability
- both teams' fair moneylines
- expandable market/model detail

Projected winner and official ML pick are deliberately separate. An official pick requires a current paired moneyline, >= 4 percentage points of model edge versus the two-way no-vig market, and >= 52% model win probability.

## Receipts
SQLite table `ml_receipts` stores official ML picks using a unique game key and INSERT OR IGNORE, so a refresh cannot rewrite the original snapshot.
Stored at release: model probability, fair ML, market ML, no-vig market probability, edge, confidence, book and timestamp.
Grading fields: closing ML, W/L/PUSH, 1-unit profit, probability-space CLV.
Dashboard: record, units, ROI, win rate, average CLV, official pick count.

GET /api/receipts
POST /api/receipts/<id>/grade with JSON such as {"result":"W","closing_ml":-125}

Important: automatic final-score/result ingestion is not fabricated in V4.8. Results can be graded through the endpoint; an external results feed can be wired later.
