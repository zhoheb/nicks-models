import re,html,urllib.request
URL="https://data.vsin.com/betting-splits/?source=DK&sport=NFL"
def _clean(x):
    return re.sub(r"\s+"," ",html.unescape(re.sub(r"<[^>]+>"," ",x))).strip()
def nfl():
    try:
        req=urllib.request.Request(URL,headers={"User-Agent":"Mozilla/5.0 NFL-Edge/4.4"})
        with urllib.request.urlopen(req,timeout=15) as r:text=r.read().decode("utf-8","ignore")
        # Public page structure can change. Extract rows only when a table is present.
        trs=re.findall(r"<tr\b[^>]*>(.*?)</tr>",text,re.I|re.S)
        rows=[]
        for tr in trs:
            cells=[_clean(x) for x in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>",tr,re.I|re.S)]
            if len(cells)>=10 and any("%" in c for c in cells):
                # Expected public VSiN order: team, spread, spread handle, spread bets,
                # total, total handle, total bets, ML, ML handle, ML bets.
                team=cells[0]
                if not team or team.lower() in ("team","spread"):continue
                rows.append({"team":team,"spread":cells[1],"spread_money_pct":cells[2],
                    "spread_bet_pct":cells[3],"total":cells[4],"total_money_pct":cells[5],
                    "total_bet_pct":cells[6],"moneyline":cells[7],"ml_money_pct":cells[8],
                    "ml_bet_pct":cells[9]})
        return {"ok":bool(rows),"status":"LIVE" if rows else "UNAVAILABLE",
                "source":"VSiN / DraftKings public betting splits","url":URL,"data":rows,
                "message":None if rows else "Public splits were not readable from the source page."}
    except Exception as e:
        return {"ok":False,"status":"UNAVAILABLE","source":"VSiN / DraftKings public betting splits",
                "url":URL,"data":[],"message":str(e)}
