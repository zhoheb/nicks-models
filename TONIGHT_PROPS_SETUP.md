# Credit-safe sportsbook updates

Normal dashboard usage never fetches paid odds. In the project directory, with the virtual environment activated:

1. Set the private API key in `backend/.env` (copy `backend/.env.example`).
2. To update moneylines, spreads and totals for all upcoming NFL games: `python backend/update_odds.py`.
3. To update only tonight's four player prop markets: `python backend/update_odds.py --tonight-props`.

The tonight command uses the **cached game-odds slate**, chooses exactly one upcoming game with a kickoff date matching today in US Eastern time, and refuses to spend credits when there is no such game or more than one game. Update the game odds first if cache is stale. It asks for YES before paid requests. Four prop markets: passing yards, rushing yards, receiving yards, receptions. It cannot guarantee the provider's credit charge before making the request; the response displays the reported last request cost and remaining quota. There is a 60-minute cooldown per cache target. No automatic paid requests.
