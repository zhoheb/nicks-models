# V5.0 Betting Board (market-first)

The model no longer starts from "who wins". It starts from the market.

1. Every book's two-sided price (moneyline, spread, total) is devigged with the power method to a fair probability.
2. Sharp books and exchanges set the fair line, weighted: Pinnacle 1.0, Novig 0.8, Betfair Exchange 0.8, ProphetX 0.75, BetOnline 0.7, Kalshi 0.6. Soft books (FanDuel 0.25, DraftKings 0.2, BetMGM 0.15, BetRivers 0.1) only set the fair line if no sharp book is in the pull.
3. Exchange liquidity: The Odds API gives prices, not traded volume, so an exchange's weight scales with how tight its two-way market is (tight = liquid).
4. Different lines are compared using NFL key-number landing rates (3, 7, 10, 6, 4, 14...), so +3.5 is correctly worth more than +3.
5. The football model is one input, blended at 15% by default (change it on the tab, or 0 to switch it off).
6. A bet = a price at a book you can use that beats the fair probability. EV accounts for pushes on whole-number lines.
7. Stake = bankroll x Kelly fraction (quarter by default) x full Kelly x confidence multiplier, capped at 3% of bankroll per bet:
   - Market width: sharp book hold over 3% (x0.85), 4.5% (x0.7), 6% (x0.5); sharp books more than 3 points apart x0.85.
   - Crossed market (an arb exists between two books at the same line): x1.25.
   - Market activity: props x0.5, lines more than 5 days before kickoff x0.8.
   - +EV against every sharp book (at least 2, not counting the book you bet at): x2.
   - Football model disagrees: x0.75. No sharp book in the pull: x0.5.
   - Total multiplier capped at x2.5.

Files: backend/market_engine.py (engine), backend/betting_board.py (Terminal version), /api/betting-board, Betting Board tab (betting_board.js/.css).
Odds: backend/update_odds.py now pulls 10 books (sharp + exchanges + US books) for about 3 credits, and keeps a copy of every pull in data/odds_cache/history/ for line-movement and CLV tracking later.
Circa is not offered by The Odds API.

# V5.1 Game script

backend/game_script.py turns the sharp spread and total (football model if no odds are cached) into each team's expected margin and points.
- Pass rate moves 0.7 points per point of expected deficit (capped at 8): trailing teams throw more, leading teams run more.
- Plays move 0.4% per point of game total (capped at 4%).
- Only the difference from the team's season-average margin and total is applied (shrunk with few games), because player averages already contain the team's usual script. Example: a team that usually wins by 7 but is only a 3-point favorite will throw a bit more than usual.
- Applied to: every player projection in prop_model (pass yds/att/completions/INTs, receptions, rec yds, targets use pass volume; RB rushing uses run volume; QB rushing uses plays only; pass TDs at half strength; rec/rush TDs left to Law of TDs), and the Law of TDs projected yards plus the rec/rush TD split.
- Betting Board now includes player props (Over/Under markets in cached props files): market-first devig, projection blended at 35% (setting), thin-market x0.5, game script supporting the side x1.1 or against it x0.8, projection weaker than market x0.75. One line per player and side (best EV).
- update_sunday_props.py now asks for Pinnacle, Novig, ProphetX and BetOnline props too (same credit cost: up to 10 books count as one).

# V5.2 Cleanup round
- Removed the Market Flow and Tonight Best Bets tabs (and their 60-second background refresh calls).
- Matchups tab (was Receiver Matchup Fit): team vs team cards per game, each offense vs the other defense, pass score and run score (0-100: defense softness x game-script volume), lean (air / ground / balanced / tough). New running-back table: carries/g, opponent RB rush yds/g and yards per carry allowed (ranked), run volume from game script, projected rush + rec yds, verdict SMASH/GOOD/NEUTRAL/AVOID. Defense table adds "vs RB runs".
- Betting Board grades every bet 1-5 (5 = best, 1 = riskiest): edge size, confidence multiplier, sharp-book support, model/projection agreement, game script, crossed market; props a little lower; LEAN max 2, PASS = 1. A 5 needs the model not to disagree.
- Player projections = baseline (opportunities x efficiency) x defense matchup (law_of_touchdowns.defense_matchup: what the opponent allows per game in that stat to that position, shrunk by games, capped 0.80-1.25) x game script. Opponents now come from the nflverse schedule, so this works before the game model is trained. Player Props tab shows base / D / script.
- Player Unders tab (/api/player-unders): every cached Under line with projection, baseline x defense x script, fair price, EV, grade, stake.
- 1st Quarter tab (first_quarter.py, /api/first-quarter): 1Q ML (tie = push), spread, total, team totals, QB 1Q pass yards. 1Q model = sharp team total x team 1Q scoring share (vs opponent 1Q share allowed), TD/FG Poisson scoring so 0-0 and ties are priced; QB 1Q yards = shrunk 1Q average x script x pass defense. Odds via update_first_quarter.py (about 5 credits per game, capped, dry-run first).
