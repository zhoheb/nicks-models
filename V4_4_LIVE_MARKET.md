# V4.4 Live Market Integration

Implemented:
- backend/.env is actually loaded with python-dotenv.
- FanDuel is the default bookmaker (`ODDS_BOOKMAKERS=fanduel`).
- Current FanDuel spread, moneyline and total markets via The Odds API.
- Event-level FanDuel NFL player-prop board for passing, rushing and receiving markets.
- Raw FanDuel props display even when the statistical prop model cannot yet project that player/market.
- Two-sided model fair board always displays model spread, win probability, fair moneyline, projected score and team totals independently of sportsbook connectivity.
- VSiN/DraftKings public betting-splits adapter with explicit source labeling and graceful UNAVAILABLE status if the public page cannot be parsed.
- Best Bets remains gated on actual current market prices and does not invent sportsbook data.

Required local secret:
`backend/.env`
with:
`ODDS_API_KEY=YOUR_KEY`
`ODDS_BOOKMAKERS=fanduel`

Important:
- FanDuel pricing and VSiN/DraftKings betting splits are different sources and are labeled separately.
- Handle-minus-bets is not automatically classified as professional/sharp action.
- The Odds API usage quota can be consumed by event-level prop calls; dashboard refresh remains 60 seconds in this build.
