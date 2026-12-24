import os
from pathlib import Path
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent / ".env")
except Exception:
    pass

PORT=int(os.getenv("PORT","8765"))
ODDS_API_KEY=os.getenv("ODDS_API_KEY","").strip()
ODDS_REGIONS=os.getenv("ODDS_REGIONS","us").strip()
# V5.0: sharp books + exchanges first, then books you can bet. Max 10 keeps each pull at 1 credit per market.
ODDS_BOOKMAKERS=os.getenv("ODDS_BOOKMAKERS","pinnacle,betonlineag,novig,prophetx,kalshi,betfair_ex_eu,fanduel,draftkings,betmgm,betrivers").strip()
SPORT="americanfootball_nfl"
SPLITS_SOURCE=os.getenv("SPLITS_SOURCE","vsin").strip().lower()
