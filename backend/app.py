from datetime import datetime,timezone
from pathlib import Path
import json
from flask import Flask,jsonify,send_from_directory,request
from flask_cors import CORS
from config import PORT,ODDS_API_KEY
import nfl_feed,odds_feed,splits_feed
import predictor,prop_model,store,availability,best_bets,prop_scanner,underdog_lab,coverage_matchups
import time
import matchup_fit
import law_of_touchdowns
import market_engine
import game_script
import first_quarter
import pick_tracker
ROOT=Path(__file__).resolve().parent.parent
RUNTIME={"server_started":datetime.now(timezone.utc).isoformat(),"odds_last_requested":None,"predictions_last_requested":None,"props_last_requested":None}
app=Flask(__name__,static_folder=str(ROOT),static_url_path="");CORS(app)
def stamp(x,src):return {"source":src,"observed_at":datetime.now(timezone.utc).isoformat(),**x}

def _fair_american(p):
    try:p=float(p)
    except:return None
    if p<=0 or p>=1:return None
    return round(-100*p/(1-p)) if p>=.5 else round(100*(1-p)/p)

def _two_sided(g):
    hp=float(g.get("home_win_prob") or .5); ap=1-hp
    hs=float(g.get("adjusted_fair_home_spread",g.get("fair_home_spread")) or 0)
    return {
        "date":g.get("date"),"time":g.get("time"),"away":g.get("away"),"home":g.get("home"),
        "away_fair_spread":round(-hs,1),"home_fair_spread":round(hs,1),
        "away_win_prob":round(ap,4),"home_win_prob":round(hp,4),
        "away_fair_moneyline":_fair_american(ap),"home_fair_moneyline":_fair_american(hp),
        "projected_away":g.get("projected_away"),"projected_home":g.get("projected_home"),
        "projected_total":g.get("projected_total"),
        "away_team_total":g.get("projected_away"),"home_team_total":g.get("projected_home"),
        "features_available":g.get("features_available"),"features_total":g.get("features_total")
    }


def _norm_team(x):return str(x or "").strip().lower()
def _implied(o):
    try:o=float(o)
    except:return None
    return 100/(o+100) if o>0 else abs(o)/(abs(o)+100)
def _full_team(x):
    # Model uses nflverse codes (KC); The Odds API uses full names (Kansas City Chiefs).
    return _norm_team(best_bets.TEAM.get(str(x or "").strip().upper(),x))
def _find_event(g,events):
    ah,hh=_full_team(g.get("away")),_full_team(g.get("home"))
    for e in events or []:
        if _full_team(e.get("away_team"))==ah and _full_team(e.get("home_team"))==hh:return e
    return None
def _ml_pair(event):
    if not event:return None
    for b in event.get("bookmakers",[]):
        for m in b.get("markets",[]):
            if m.get("key")=="h2h" and len(m.get("outcomes",[]))>=2:
                return b.get("title") or b.get("key"),m.get("outcomes",[])
    return None
def _game_view(g,events):
    hp=float(g.get("home_win_prob") or .5); ap=1-hp
    home,away=g.get("home"),g.get("away")
    winner=home if hp>=.5 else away; wp=max(hp,ap)
    view={"date":g.get("date"),"time":g.get("time"),"away":away,"home":home,
          "projected_away":g.get("projected_away"),"projected_home":g.get("projected_home"),
          "projected_winner":winner,"winner_probability":round(wp,4),
          "home_probability":round(hp,4),"away_probability":round(ap,4),
          "home_fair_ml":_fair_american(hp),"away_fair_ml":_fair_american(ap),
          "model_pick":"NO ML BET","pick_team":None,"market_ml":None,"probability_edge":None,
          "confidence":"NO BET","book":None,
          "base_fair_home_spread":g.get("base_fair_home_spread"),"context_adjustment_home_points":g.get("context_adjustment_home_points"),
          "context_reasons":g.get("context_reasons",[]),"context_status":g.get("context_status"),"injury_feed_status":g.get("injury_feed_status")}
    e=_find_event(g,events); pair=_ml_pair(e)
    if not pair:return view
    book,outs=pair; d={_norm_team(o.get("name")):o for o in outs}
    ho=d.get(_full_team(home)); ao=d.get(_full_team(away))
    if not ho or not ao:return view
    hi,ai=_implied(ho.get("price")),_implied(ao.get("price"))
    if hi is None or ai is None or hi+ai<=0:return view
    hn,an=hi/(hi+ai),ai/(hi+ai)
    hedge=hp-hn;aedge=ap-an
    if hedge>=aedge: team,prob,fair,price,edge=home,hp,_fair_american(hp),ho.get("price"),hedge
    else: team,prob,fair,price,edge=away,ap,_fair_american(ap),ao.get("price"),aedge
    # Strict official receipt threshold: >=4 percentage-point no-vig edge and >=52% model win probability.
    if edge>=.04 and prob>=.52:
        score=round(min(100,50+edge*500+(prob-.5)*100),1)
        conf="STRONG" if score>=80 else "MEDIUM" if score>=65 else "LEAN"
        view.update({"model_pick":f"{team} ML","pick_team":team,"market_ml":price,
                     "pick_probability":round(prob,4),"pick_fair_ml":fair,
                     "no_vig_market_probability":round(hn if team==home else an,4),
                     "probability_edge":round(edge,4),"confidence":conf,"strength_score":score,"book":book})
    return view
def _receipt_summary(rows):
    graded=[r for r in rows if r.get("result") in ("W","L","PUSH")]
    wins=sum(r["result"]=="W" for r in graded); losses=sum(r["result"]=="L" for r in graded)
    pushes=sum(r["result"]=="PUSH" for r in graded); units=sum(float(r.get("profit_units") or 0) for r in graded)
    staked=sum(float(r.get("stake_units") or 0) for r in graded)
    clv=[float(r["clv_probability"]) for r in rows if r.get("clv_probability") is not None]
    return {"record":f"{wins}-{losses}"+(f"-{pushes}" if pushes else ""),"wins":wins,"losses":losses,"pushes":pushes,
            "units":round(units,2),"roi":round(units/staked,4) if staked else None,
            "win_rate":round(wins/(wins+losses),4) if wins+losses else None,
            "avg_clv_probability":round(sum(clv)/len(clv),4) if clv else None,"official_picks":len(rows)}

@app.get("/")
def index():return send_from_directory(ROOT,"index.html")

@app.get("/api/underdog-lab")
def underdog_lab_api():
    try:return jsonify(stamp({"ok":True,"data":underdog_lab.board()},"NFL Edge opponent-adjusted underdog diagnostics"))
    except Exception as e:return jsonify(stamp({"ok":False,"message":str(e)},"NFL Edge underdog diagnostics")),500

@app.get("/api/games-board")
def games_board():
    try:
        pred=availability.apply_all(predictor.current_predictions())
        odds=odds_feed.featured(); events=odds.get("data",[]) if odds.get("ok") else []
        views=[_game_view(g,events) for g in pred.get("games",[])]
        # Snapshot official picks once per game; INSERT OR IGNORE makes the receipt immutable.
        now=datetime.now(timezone.utc).isoformat()
        for v in views:
            if not v.get("pick_team"):continue
            key=f'{v.get("date")}|{v.get("away")}|{v.get("home")}'
            store.save_ml_receipt({"created_at":now,"game_key":key,"game_date":v.get("date"),"game_time":v.get("time"),
                "away":v.get("away"),"home":v.get("home"),"selection":v.get("pick_team"),
                "model_probability":v.get("pick_probability"),"fair_ml":v.get("pick_fair_ml"),
                "market_ml":v.get("market_ml"),"no_vig_market_probability":v.get("no_vig_market_probability"),
                "probability_edge":v.get("probability_edge"),"strength_score":v.get("strength_score"),
                "strength_label":v.get("confidence"),"book":v.get("book"),"stake_units":1.0})
        return jsonify(stamp({"ok":True,"data":{"games":views,"market_status":odds.get("status")}},"NFL Edge V4.8 games board"))
    except Exception as e:return jsonify(stamp({"ok":False,"message":str(e),"data":{"games":[]}},"NFL Edge V4.8 games board")),500

@app.get("/api/receipts")
def receipt_board():
    rows=store.receipts()
    return jsonify(stamp({"ok":True,"data":{"summary":_receipt_summary(rows),"receipts":rows,
        "note":"Official ML picks are immutable snapshots. Results/closing prices can be graded without changing the original pick."}},"NFL Edge V4.8 receipts"))

@app.get("/api/board-picks")
def board_picks_api():
    """Betting Board pick records by grade. Grades finished games from nflverse; no Odds API credits."""
    notes=[]
    try:pick_tracker.refresh_closing()
    except Exception as e:notes.append(f"Closing prices not updated ({e})")
    try:
        n,note=pick_tracker.grade_open()
        if note:notes.append(note)
    except Exception as e:notes.append(f"Auto-grading skipped ({e})")
    try:return jsonify(stamp({"ok":True,"data":{**pick_tracker.summary(),"notes":notes}},"NFL Edge V5.4 pick records"))
    except Exception as e:return jsonify(stamp({"ok":False,"message":str(e),"data":{}},"NFL Edge V5.4 pick records")),500

@app.post("/api/board-picks/<int:pick_id>/grade")
def board_pick_grade(pick_id):
    body=request.get_json(silent=True) or {}
    ok=pick_tracker.set_result(pick_id,str(body.get("result","")).upper())
    return jsonify(stamp({"ok":ok,"data":pick_tracker.summary()},"NFL Edge V5.4 pick records"))

@app.post("/api/receipts/<int:receipt_id>/grade")
def grade_receipt(receipt_id):
    body=request.get_json(silent=True) or {}
    result=str(body.get("result") or "").upper() or None
    if result not in (None,"W","L","PUSH"):return jsonify({"ok":False,"message":"result must be W, L, or PUSH"}),400
    ok=store.update_receipt(receipt_id,body.get("closing_ml"),result)
    rows=store.receipts()
    return jsonify(stamp({"ok":ok,"data":{"summary":_receipt_summary(rows),"receipts":rows}},"NFL Edge V4.8 receipts"))

@app.get("/api/health")
def health():return jsonify(stamp({"ok":True,"version":"6.1-prop-starters-sim","feeds":{"nflverse":"CONNECTED","odds":"CONFIGURED" if ODDS_API_KEY else "MISSING_API_KEY"}},"local-engine"))
@app.get("/api/schedule")
def schedule():
    try:return jsonify(stamp({"ok":True,"data":nfl_feed.schedule()},"nflverse"))
    except Exception as e:return jsonify(stamp({"ok":False,"message":str(e),"data":[]},"nflverse")),500
@app.get("/api/player-trends")
def players():
    try:return jsonify(stamp({"ok":True,"data":nfl_feed.player_trends()},"nflverse"))
    except Exception as e:return jsonify(stamp({"ok":False,"message":str(e),"data":[]},"nflverse")),500
@app.get("/api/team-trends")
def teams():
    try:return jsonify(stamp({"ok":True,"data":nfl_feed.team_trends()},"nflverse"))
    except Exception as e:return jsonify(stamp({"ok":False,"message":str(e),"data":[]},"nflverse")),500
@app.get("/api/odds")
def odds():
    RUNTIME["odds_last_requested"]=datetime.now(timezone.utc).isoformat()
    return jsonify(stamp(odds_feed.featured(),"The Odds API"))
@app.get("/api/props/<event_id>")
def props(event_id):return jsonify(stamp(odds_feed.props(event_id),"The Odds API"))
@app.get("/api/snapshot")
def snapshot():
    d={"feeds":{"nflverse":"CONNECTED","odds":"CONFIGURED" if ODDS_API_KEY else "MISSING_API_KEY"}}
    try:d["schedule"]=nfl_feed.schedule()
    except Exception as e:d["schedule_error"]=str(e)
    d["odds"]=odds_feed.featured()
    return jsonify(stamp({"ok":True,"data":d},"NFL Edge aggregator"))

@app.get("/api/predictions")
def predictions():
    RUNTIME["predictions_last_requested"]=datetime.now(timezone.utc).isoformat()
    try:return jsonify(stamp({"ok":True,"data":predictor.current_predictions()},"NFL Edge trained football model"))
    except Exception as e:return jsonify(stamp({"ok":False,"message":str(e),"data":{"status":"ERROR","games":[]}},"NFL Edge trained football model")),500
@app.get("/api/adjusted-predictions")
def adjusted_predictions():
    RUNTIME["predictions_last_requested"]=datetime.now(timezone.utc).isoformat()
    try:return jsonify(stamp({"ok":True,"data":availability.apply_all(predictor.current_predictions())},"NFL Edge availability overlay"))
    except Exception as e:return jsonify(stamp({"ok":False,"message":str(e),"data":{"status":"ERROR","games":[]}},"NFL Edge availability overlay")),500

@app.get("/api/prop-projections")
def prop_projections():
    RUNTIME["props_last_requested"]=datetime.now(timezone.utc).isoformat()
    try:
        ctx=predictor.current_predictions().get("games",[])
        return jsonify(stamp({"ok":True,"data":prop_model.projections(game_context=ctx)},"NFL Edge V4.4 prop engine"))
    except Exception as e:return jsonify(stamp({"ok":False,"message":str(e),"data":{"status":"ERROR","props":[]}},"NFL Edge player baseline model")),500
@app.get("/api/prop-market-scan")
def prop_market_scan():
    """Fetch current NFL events, then price player markets against V4.2 projections."""
    RUNTIME["props_last_requested"]=datetime.now(timezone.utc).isoformat()
    try:
        featured=odds_feed.featured()
        payloads=[]
        if featured.get("ok"):
            for event in featured.get("data",[])[:16]:
                eid=event.get("id")
                if eid: payloads.append(odds_feed.props(eid))
        ctx=predictor.current_predictions().get("games",[])
        return jsonify(stamp({"ok":True,"data":prop_model.projections(game_context=ctx,market_payloads=payloads)},"NFL Edge V4.4 prop market scanner"))
    except Exception as e:
        return jsonify(stamp({"ok":False,"message":str(e),"data":{"status":"ERROR","props":[]}},"NFL Edge V4.4 prop market scanner")),500

@app.get("/api/model-run")
def model_run():return jsonify(stamp({"ok":True,"data":store.latest_run()},"NFL Edge model store"))


@app.get("/api/data-status")
def data_status():
    try:
        live=predictor.live_data_status()
        run=store.latest_run() or {}
        override=ROOT/"data"/"availability_overrides.json"
        availability_mtime=datetime.fromtimestamp(override.stat().st_mtime,timezone.utc).isoformat() if override.exists() else None
        return jsonify(stamp({
            "ok":True,
            "version":"5.9-prop-defense-filters",
            "dashboard_refresh_seconds":60,
            "football_feature_refresh_seconds":live.get("feature_cache_ttl_seconds",900),
            "live_features":live,
            "model":{
                "coefficients_trained_on":"2016-2023",
                "validation_season":2024,
                "test_season":2025,
                "latest_training_run":run.get("created_at"),
                "model_version":run.get("model_version") or "4.1-efficiency",
                "automatic_coefficient_retraining":False
            },
            "odds":{
                "configured":bool(ODDS_API_KEY),
                "last_requested":RUNTIME.get("odds_last_requested"),
                "refresh_policy":"dashboard requests every 60 seconds when open"
            },
            "availability":{
                "mode":"automatic nflverse injuries when available + manual override",
                "last_file_change":availability_mtime,
                "automatic_injury_feed":False
            },
            "weather":{
                "mode":"nflverse schedule fields when available",
                "automatic_dedicated_weather_feed":False
            },
            "runtime":RUNTIME
        },"NFL Edge freshness monitor"))
    except Exception as e:
        return jsonify(stamp({"ok":False,"message":str(e)},"NFL Edge freshness monitor")),500




@app.route("/api/manual-props",methods=["GET","POST"])
def manual_props():
    """Local fallback board. Never labels manual values as live sportsbook data."""
    path=ROOT/"data"/"tonight_props_fallback.json"
    if request.method=="POST":
        body=request.get_json(silent=True) or {}
        rows=body.get("rows",[])
        if not isinstance(rows,list):
            return jsonify({"ok":False,"message":"rows must be a list"}),400
        payload={"status":"FALLBACK","source":body.get("source","Manual/current prop fallback"),
                 "note":"Manual fallback; not a live sportsbook feed.","rows":rows}
        path.write_text(json.dumps(payload,indent=2))
        return jsonify(stamp({"ok":True,"data":payload},"NFL Edge manual prop fallback"))
    try: payload=json.loads(path.read_text()) if path.exists() else {"status":"FALLBACK","rows":[]}
    except Exception: payload={"status":"FALLBACK","rows":[]}
    return jsonify(stamp({"ok":True,"data":payload},"NFL Edge manual prop fallback"))

@app.get("/api/market-board")
def market_board():
    """Always returns model fair lines; live FanDuel fields are optional."""
    try:
        pred=availability.apply_all(predictor.current_predictions())
        games=pred.get("games",[])
        if not games:return jsonify(stamp({"ok":True,"data":{"games":[]}},"NFL Edge V4.4 fair board"))
        first=min((g.get("date","9999"),g.get("time","99:99")) for g in games)
        chosen=[g for g in games if (g.get("date",""),g.get("time",""))==first]
        fairs=[_two_sided(g) for g in chosen]
        odds=odds_feed.featured()
        return jsonify(stamp({"ok":True,"data":{"games":fairs,"sportsbook":odds,
            "bookmaker":"FanDuel" if ODDS_BOOKMAKERS=="fanduel" else ODDS_BOOKMAKERS or "US books"}},"NFL Edge V4.4 fair + market board"))
    except Exception as e:
        return jsonify(stamp({"ok":False,"message":str(e),"data":{"games":[]}},"NFL Edge V4.4 fair + market board")),500

@app.get("/api/tonight-props")
def tonight_props():
    """Raw sportsbook prop board for the earliest upcoming NFL event(s), independent of model coverage."""
    try:
        f=odds_feed.featured()
        if not f.get("ok"):
            return jsonify(stamp({"ok":True,"data":{"status":f.get("status"),"message":f.get("message"),
                "bookmaker":"FanDuel","events":[],"rows":[]}},"FanDuel via The Odds API"))
        events=f.get("data") or []
        if not events:return jsonify(stamp({"ok":True,"data":{"status":"NO_EVENTS","events":[],"rows":[]}},"FanDuel via The Odds API"))
        first=min(e.get("commence_time","9999") for e in events)
        selected=[e for e in events if e.get("commence_time")==first]
        rows=[]; meta=[]
        for e in selected:
            pb=odds_feed.prop_board(e.get("id"))
            meta.append({"id":e.get("id"),"away":e.get("away_team"),"home":e.get("home_team"),
                         "commence_time":e.get("commence_time"),"status":pb.get("status")})
            for r in pb.get("rows",[]):rows.append({**r,"event_id":e.get("id"),
                "away":e.get("away_team"),"home":e.get("home_team"),"commence_time":e.get("commence_time")})
        return jsonify(stamp({"ok":True,"data":{"status":"LIVE" if rows else "NO_PROP_MARKETS",
            "bookmaker":"FanDuel","events":meta,"rows":rows}},"FanDuel via The Odds API"))
    except Exception as e:
        return jsonify(stamp({"ok":False,"message":str(e),"data":{"events":[],"rows":[]}},"FanDuel via The Odds API")),500

@app.get("/api/betting-splits")
def betting_splits():
    return jsonify(stamp({"ok":True,"data":splits_feed.nfl()},"VSiN public DraftKings splits"))


@app.get("/api/matchup-fit")
def matchup_fit_api():
    return jsonify(stamp({"ok":True,"data":matchup_fit.analyze()},"Sourced coverage and alignment matchup diagnostics; no paid odds requests"))

@app.get("/api/law-of-touchdowns")
def law_of_touchdowns_api():
    try:return jsonify(stamp({"ok":True,"data":law_of_touchdowns.board(force=request.args.get("refresh")=="1")},"NFL Edge V4.9 Law of Touchdowns; cached odds only, no API credits"))
    except Exception as e:return jsonify(stamp({"ok":False,"message":str(e),"data":{"games":[],"players":[]}},"NFL Edge V4.9 Law of Touchdowns")),500

@app.get("/api/receiver-matchups")
def receiver_matchups_api():
    try:
        b=law_of_touchdowns.board(force=request.args.get("refresh")=="1")
        return jsonify(stamp({"ok":True,"data":{"status":b.get("status"),"week":b.get("week"),"rows":b.get("receiver_matchups",[]),"rushers":b.get("rush_matchups",[]),"games":b.get("team_matchups",[]),
            "defenses":b.get("defense_profiles",[]),"coverage_source":b.get("coverage_source"),"notes":b.get("notes",[])}},"NFL Edge V4.9 receiver matchups; no API credits"))
    except Exception as e:return jsonify(stamp({"ok":False,"message":str(e),"data":{"rows":[],"defenses":[]}},"NFL Edge V4.9 receiver matchups")),500

@app.get("/api/coverage-matchups")
def coverage_matchups_api():
    return jsonify(stamp({"ok":True,"data":coverage_matchups.board()},"User-supplied sourced coverage data; no paid odds requests"))

@app.get("/api/all-player-predictions")
def all_player_predictions():
    """Every supported player/stat projection plus any verified live/fallback market line."""
    try:
        games=availability.apply_all(predictor.current_predictions()).get("games",[])
        live=odds_feed.featured()
        payloads=[]
        if live.get("ok"):
            for event in live.get("data",[])[:16]:
                if event.get("id"): payloads.append(odds_feed.props(event["id"]))
        result=prop_model.projections(game_context=games,market_payloads=payloads)
        props=result.get("props",[])
        path=ROOT/"data"/"tonight_props_fallback.json"
        fallback=json.loads(path.read_text()) if path.exists() else {"rows":[]}
        props=prop_scanner.attach_fallback(props,fallback)
        ranked=prop_scanner.rank_all(props)
        return jsonify(stamp({"ok":True,"data":{"status":result.get("status"),"projections":props,
            "ranked_lines":ranked,"best":prop_scanner.best(ranked),
            "markets_supported":list(prop_model.MARKETS.keys()),
            "note":"Every supported player/stat is projected from historical data. Best selections require a verified line; EV is shown only when a verified price exists."}},
            "NFL Edge V4.7 comprehensive prop engine"))
    except Exception as e:
        return jsonify(stamp({"ok":False,"message":str(e),"data":{"projections":[],"ranked_lines":[],"best":[]}},
                             "NFL Edge V4.7 comprehensive prop engine")),500

@app.get("/api/best-bets")
def best_bets_api():
    """Current slate only. Returns no bet when live market data or a minimum model edge is absent."""
    try:
        raw=predictor.current_predictions()
        adjusted=availability.apply_all(raw)
        games=adjusted.get("games",[])
        odds=odds_feed.featured()
        prop_payloads=[]
        if odds.get("ok"):
            for event in odds.get("data",[])[:16]:
                if event.get("id"): prop_payloads.append(odds_feed.props(event["id"]))
        props=prop_model.projections(game_context=games,market_payloads=prop_payloads).get("props",[])
        gb=best_bets.game_bets(games,odds)
        pb=best_bets.prop_bets(props)
        ranked=best_bets.rank(gb,pb)
        return jsonify(stamp({"ok":True,"data":{"status":"LIVE" if odds.get("ok") else odds.get("status","NO_MARKET"),
            "bets":ranked,"game_candidates":gb,"prop_candidates":pb,
            "note":"Ranked only when a current sportsbook line exists; no fabricated prices or edges."}},"NFL Edge V4.2 best-bets scanner"))
    except Exception as e:
        return jsonify(stamp({"ok":False,"message":str(e),"data":{"bets":[]}},"NFL Edge V4.2 best-bets scanner")),500

def _num(k,d):
    try:return float(request.args.get(k,d))
    except (TypeError,ValueError):return d

def _board_inputs(use_model=True,props=True,all_weeks=False):
    """Shared inputs for the Betting Board, Player Unders and 1st Quarter tabs (cached odds only)."""
    preds,model_note=None,"Football model blended in."
    if use_model:
        try:
            p=availability.apply_all(predictor.current_predictions())
            if p.get("status")=="TRAINED":preds=p.get("games",[])
            else:model_note="Football model not trained yet; game lines use the market alone."
        except Exception as e:model_note=f"Football model unavailable ({e}); game lines use the market alone."
    else:model_note="Football model switched off; using the market alone."
    odds=odds_feed.featured()
    if not all_weeks:odds=market_engine.current_week_payload(odds)  # current NFL week only (?all_weeks=1 for everything)
    prop_payloads,prop_rows,prop_note=[],[],None
    if props and odds.get("ok"):
        for e in odds.get("data",[]):
            if e.get("id"):
                pp=odds_feed.props(e["id"])
                if pp.get("ok"):prop_payloads.append(pp)
        if prop_payloads and use_model:
            try:prop_rows=prop_model.projections(game_context=preds or [],market_payloads=prop_payloads).get("props",[])
            except Exception as e:prop_note=f"Player projections unavailable ({e}); props use the market alone."
        if not prop_payloads:prop_note="No player props cached. Run update_week_extras.py to add them."
    return preds,model_note,odds,prop_payloads,prop_rows,prop_note

def _books():
    return [x.strip() for x in request.args.get("books","").split(",") if x.strip()] or None

@app.get("/api/betting-board")
def betting_board_api():
    """V5.2 market-first board: devigged sharp consensus, model + game script as inputs, Kelly stakes, grades 1-5."""
    a=request.args
    preds,model_note,odds,prop_payloads,prop_rows,prop_note=_board_inputs(a.get("use_model","1")!="0",a.get("props","1")!="0",request.args.get("all_weeks")=="1")
    try:
        d=market_engine.board(preds,bankroll=_num("bankroll",1000),kelly_fraction=_num("kelly",.25),
            model_weight=_num("model_weight",.15),min_ev=_num("min_ev",.02),max_bet_pct=_num("max_bet",.03),my_books=_books(),profit_rules=a.get("profit_rules","1")!="0",
            payload=odds,prop_rows=prop_rows,prop_payloads=prop_payloads,prop_model_weight=_num("prop_model_weight",.35),tier_size=int(_num("per_grade",market_engine.TIER_SIZE)),
            min_price=_num("min_odds",market_engine.BOARD_MIN_PRICE),max_price=_num("max_odds",market_engine.BOARD_MAX_PRICE))
        d["model_note"]=model_note;d["prop_note"]=prop_note
        # V5.4: every BET is saved once for the Receipts tab records (per grade).
        try:d["picks_logged"]=pick_tracker.log(d.get("bets",[]))
        except Exception as e:d["picks_log_error"]=str(e)
        try:d["game_script"]=game_script.board(preds)
        except Exception as e:d["game_script"]=[];d["game_script_note"]=str(e)
        return jsonify(stamp({"ok":True,"data":d},"NFL Edge V5.2 market-first betting board"))
    except Exception as e:
        return jsonify(stamp({"ok":False,"message":str(e),"data":{"bets":[]}},"NFL Edge V5.2 market-first betting board")),500

@app.get("/api/prop-filters")
def prop_filters_api():
    """V5.9: defense rankings (points + yards allowed) and every player prop skipped for a new situation."""
    try:
        import prop_filters
        if not prop_filters._LAST["skipped"]:
            try:prop_model.projections(game_context=[])
            except Exception:pass
        return jsonify(stamp({"ok":True,"data":prop_filters.report(prop_model._STATS.get("df"),prop_model.LIVE_SEASON)},"NFL Edge V5.9 prop filters"))
    except Exception as e:
        return jsonify(stamp({"ok":False,"message":str(e),"data":{"defenses":[],"skipped":[]}},"NFL Edge V5.9 prop filters")),500

@app.get("/api/player-unders")
def player_unders_api():
    """Every cached player Under: projection (baseline x defense x game script) vs the devigged market, graded 1-5."""
    preds,model_note,odds,prop_payloads,prop_rows,prop_note=_board_inputs(True,True,request.args.get("all_weeks")=="1")
    try:
        d=market_engine.board(preds,bankroll=_num("bankroll",1000),kelly_fraction=_num("kelly",.25),min_ev=_num("min_ev",.02),
            max_bet_pct=_num("max_bet",.03),my_books=_books(),payload=odds,prop_rows=prop_rows,prop_payloads=prop_payloads,
            prop_model_weight=_num("prop_model_weight",.35),min_show_ev=-.06,prop_side="Under",game_markets=False)
        proj={(market_engine._pnorm(r.get("player","")),r.get("market")):r for r in prop_rows}
        for b in d["bets"]:
            r=proj.get((market_engine._pnorm(b["bet"].split(" Under ")[0]),b["market"]))
            if r:b.update({"team":r.get("team"),"opponent":r.get("opponent"),"baseline":r.get("baseline"),
                           "defense_factor":r.get("defense_factor"),"script_factor":r.get("script_factor"),"evidence":r.get("evidence",[])[:3],"defense_tier":r.get("defense_tier")})
        d["model_note"]=model_note;d["prop_note"]=prop_note
        try:d["coverage"]=odds_feed.coverage()
        except Exception:d["coverage"]=None
        return jsonify(stamp({"ok":True,"data":d},"NFL Edge V5.2 player unders"))
    except Exception as e:
        return jsonify(stamp({"ok":False,"message":str(e),"data":{"bets":[]}},"NFL Edge V5.2 player unders")),500

@app.get("/api/first-quarter")
def first_quarter_api():
    try:
        d=first_quarter.board(bankroll=_num("bankroll",1000),kelly_fraction=_num("kelly",.25),model_weight=_num("model_weight",.30),
            min_ev=_num("min_ev",.02),max_bet_pct=_num("max_bet",.02),my_books=_books(),all_weeks=request.args.get("all_weeks")=="1")
        try:d["coverage"]=odds_feed.coverage()
        except Exception:d["coverage"]=None
        return jsonify(stamp({"ok":True,"data":d},"NFL Edge V5.2 1st quarter board"))
    except Exception as e:
        return jsonify(stamp({"ok":False,"message":str(e),"data":{"bets":[],"games":[]}},"NFL Edge V5.2 1st quarter board")),500

@app.get("/api/tonight")
def tonight():
    try:
        p=predictor.current_predictions()
        games=p.get("games",[])
        # Return earliest upcoming game(s); dashboard can display the current slate.
        if not games:return jsonify(stamp({"ok":True,"data":{"status":p.get("status"),"games":[]}},"NFL Edge tonight test"))
        first=min((g.get("date","9999"),g.get("time","99:99")) for g in games)
        selected=[g for g in games if (g.get("date",""),g.get("time",""))==first]
        return jsonify(stamp({"ok":True,"data":{"status":p.get("status"),"games":selected}},"NFL Edge tonight test"))
    except Exception as e:
        return jsonify(stamp({"ok":False,"message":str(e),"data":{"games":[]}},"NFL Edge tonight test")),500

# V6.2 Parlay tab (/api/parlay-legs)
import parlay_builder
parlay_builder.register(app,_board_inputs,_books,_num)

if __name__=="__main__":app.run(host="127.0.0.1",port=PORT,debug=False)
