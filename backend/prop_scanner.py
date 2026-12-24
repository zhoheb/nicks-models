import math
import prop_model, best_bets

def _norm_market(m):
    return prop_model._market_name(m or "")

def fallback_pairs(payload):
    """Convert verified local rows into market records without inventing the missing side/price."""
    rows=(payload or {}).get("rows",[])
    out=[]
    for r in rows:
        market=_norm_market(r.get("market"))
        if market not in prop_model.MARKETS or r.get("line") is None: continue
        out.append({"player":r.get("player"),"market":market,"line":float(r["line"]),
                    "book":r.get("book") or (payload or {}).get("source") or "Verified fallback",
                    "side":str(r.get("side") or "").lower(),"price":r.get("price")})
    return out

def attach_fallback(projections, payload):
    """Attach a verified line to a projection if live paired sportsbook data was unavailable."""
    pairs=fallback_pairs(payload)
    for p in projections:
        if p.get("line") is not None: continue
        hits=[r for r in pairs if str(r["player"]).lower()==str(p.get("player")).lower()
              and r["market"]==p.get("market")]
        if not hits: continue
        r=min(hits,key=lambda x:abs(x["line"]-float(p.get("projection") or 0)))
        line=r["line"]; sd=float(p.get("sd") or prop_model.MARKETS[p["market"]]["sd_floor"])
        z=(line-float(p["projection"]))/sd
        over=1-prop_model._normal_cdf(z); under=1-over
        p.update({"line":line,"book":r["book"],"over_probability":round(over,4),
                  "under_probability":round(under,4),"fair_over_odds":prop_model._fair_american(over),
                  "fair_under_odds":prop_model._fair_american(under),"market_source":"VERIFIED_FALLBACK"})
        # Only one-sided published price exists in fallback, so calculate EV only for that verified side.
        if r["side"]=="over":
            p["over_odds"]=r["price"]; p["over_ev"]=round(prop_model._ev(over,r["price"]),4) if r["price"] is not None else None
        elif r["side"]=="under":
            p["under_odds"]=r["price"]; p["under_ev"]=round(prop_model._ev(under,r["price"]),4) if r["price"] is not None else None
    return projections

def rank_all(props):
    """Score every line with a projection; EV is required only for price-aware ranking."""
    rows=[]
    for p in props:
        if p.get("line") is None or p.get("over_probability") is None: continue
        # Direction comes from model probability around the line, not from unavailable no-vig data.
        side="Over" if p["over_probability"]>=.5 else "Under"
        prob=p["over_probability"] if side=="Over" else p["under_probability"]
        price=p.get("over_odds") if side=="Over" else p.get("under_odds")
        ev=p.get("over_ev") if side=="Over" else p.get("under_ev")
        # If paired live prices exist, retain the V4.3 strength stack; otherwise score evidence + probability.
        if p.get("edge") is not None:
            strength,tier,components,flags,detail=best_bets._prop_strength(p,float(p["edge"]))
        else:
            role,role_fields=best_bets._role_certainty(p)
            variance,varlabel=best_bets._variance_profile(p)
            probscore=max(0,min(100,(abs(float(prob)-.5)/.20)*100))
            evidence=85 if str(p.get("evidence_quality","")).upper()=="MEDIUM" else 55
            strength=round(.40*probscore+.25*role+.20*variance+.15*evidence,1)
            flags,unavailable=best_bets._risk_flags(p)
            tier=best_bets._tier(strength,flags)
            components={"line_probability":round(probscore,1),"role_certainty":round(role,1),
                        "variance_predictability":round(variance,1),"evidence_quality":evidence}
            detail={"role_fields_available":role_fields,"variance":varlabel,"data_unavailable":unavailable}
        rows.append({"player":p.get("player"),"team":p.get("team"),"position":p.get("position"),
                     "market":p.get("market"),"side":side,"line":p.get("line"),"projection":p.get("projection"),
                     "difference":round(float(p.get("projection"))-float(p.get("line")),1),
                     "model_probability":prob,"fair_odds":p.get("fair_over_odds") if side=="Over" else p.get("fair_under_odds"),
                     "book_odds":price,"ev":ev,"book":p.get("book"),"evidence_quality":p.get("evidence_quality"),
                     "strength_score":strength,"tier":tier,"components":components,"detail":detail,
                     "evidence":p.get("evidence",[]),"usage":p.get("usage",{})})
    # Price-aware EV first when known; otherwise probability + evidence strength.
    rows.sort(key=lambda x:((x["ev"] if x["ev"] is not None else -9),x["strength_score"],x["model_probability"]),reverse=True)
    return rows

def best(rows, limit=20):
    # A/B only; when odds exist require positive EV. Without odds, label as projection edge, not a bet.
    q=[r for r in rows if r["tier"] in ("TIER A","TIER B") and
       (r["ev"] is None or r["ev"]>0)]
    return q[:limit]
