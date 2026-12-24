const valueGames=[
 {matchup:"TEN @ NYG",market:"TEN +2.5 / ML",open:"NYG -3",current:"NYG -2.5; TEN ML ~+125 best seen",adjustment:"Jaxson Dart out; Jameis Winston starts. NYG also monitoring Burns/Thomas.",signal:"Underdog value watch",status:"WATCH",note:"This is the exact type of spot the injury engine should flag. Dart's loss materially changes New York's offense, but the market has already adjusted. Tennessee is not automatically a bet: the model must decide whether the remaining +2.5 / plus-money price is still larger than its fair probability. Tennessee has also shown a strong rushing-efficiency signal early in 2026."},
 {matchup:"SEA @ WAS",market:"WAS +7 / +7.5",open:"SEA -3.5",current:"SEA -7 to -7.5; total ~40.5",adjustment:"Jayden Daniels out; Mariota expected. Seattle price moved ~3.5–4 pts.",signal:"Buy-low check",status:"WATCH",note:"Seattle has strong early defensive indicators, so this is not a blind Washington play. The value question is whether the market moved too far after the Daniels injury. At +7.5, an outside model cited this week estimated Washington cover probability at 58.9%, making the key-number hook worth investigating."},
 {matchup:"NYJ @ DET",market:"NYJ +6.5",open:"DET -9.5",current:"DET -6.5",adjustment:"Jets defense has graded much better than public perception through two games.",signal:"Underrated defense",status:"WATCH",note:"The Jets entered the week top-six in defensive EPA/play and success rate in one current evaluation, while the market moved three points toward New York from the opener. The model should test whether the move reflects real defensive strength or early-season noise."},
 {matchup:"CIN @ PIT",market:"PIT +3.5",open:"CIN -1.5",current:"CIN -3.5; total ~42.5",adjustment:"Cincinnati attracted heavy market support; total fell about four points.",signal:"Key-number contrarian check",status:"PASS/WATCH",note:"Cincinnati's defense has strong early efficiency marks, so Pittsburgh is not a value play merely because +3.5 is available. But crossing 3 creates a price point our model should explicitly test rather than chasing Cincinnati after the move."}
];
const injuries=[
 {team:"NYG",player:"Jaxson Dart",pos:"QB",status:"Out rest of regular season / season-ending surgery reported",replacement:"Jameis Winston",impact:"VERY HIGH",treatment:"Rebuild QB efficiency, scramble value, sack/turnover and skill-player distributions."},
 {team:"NYG",player:"Brian Burns",pos:"EDGE/LB",status:"Ankle; practice concern",replacement:"Rotation",impact:"MED-HIGH",treatment:"Adjust pressure rate and opponent pass efficiency if inactive/limited."},
 {team:"NYG",player:"Andrew Thomas",pos:"OT",status:"Groin; limited in reports",replacement:"Backup OL",impact:"MED-HIGH",treatment:"Adjust pressure/sack expectation and offensive efficiency."},
 {team:"WAS",player:"Jayden Daniels",pos:"QB",status:"Expected out Week 3 with elbow injury",replacement:"Marcus Mariota",impact:"VERY HIGH",treatment:"QB downgrade plus changes to designed rushes, explosive pass rate and total."}
];
const trends=[
 ["EPA/play differential","3/5/8 games + season","Captures down-to-down efficiency better than raw W-L record.","Shift rolling window one game; never include current game."],
 ["Pass EPA / dropback","3/5/8 games","Passing efficiency is a major driver of margin and comeback ability.","Pregame only; QB-specific split when starter changes."],
 ["Success-rate differential","3/5/8 games","Measures sustainable play-to-play performance rather than a few explosive plays.","Opponent-adjust using only completed prior games."],
 ["Explosive-play rate","5/8 games","Identifies offenses/defenses creating or allowing high-leverage plays.","Regress small samples toward league average."],
 ["Turnover margin vs expected","Season + rolling","Actual turnovers are noisy; regression can identify teams with misleading records.","Do not assume turnover luck persists."],
 ["Pressure / sack rate","5/8 games","Important for QB efficiency, drive failure and matchup-specific edges.","Separate pressure created from sacks converted."],
 ["Early-down pass rate / PROE","5/8 games","Helps project pace, volume and game script.","Use neutral-situation definitions fixed before testing."],
 ["Red-zone TD rate","Season + rolling","Converts drives into points, but can be noisy.","Shrink toward league average in small samples."],
 ["Rest / travel / home","Game level","Short weeks, travel and home field can change expected margin.","Known pregame information only."],
 ["QB / injury adjustment","Game level","Starter changes can move fair spread and total materially.","Use status timestamp available before the bet."],
 ["Opening → current line","Market history","Shows where price discovery occurred and whether value has been consumed.","Never use closing line as a predictor for an earlier timestamp."],
 ["Opponent strength / schedule","Season-to-date","Prevents overrating stats accumulated against weak competition.","Only opponents played before prediction date."]
];
const featureData=[["Team efficiency / EPA",92],["QB & passing",90],["Opponent-adjusted success",82],["Injuries / replacement",80],["Explosive plays",67],["Pressure / trenches",64],["Market movement",60],["Rest / travel / weather",43]];
function cls(s){return s.includes("PASS")?"pass":s.includes("WATCH")?"lean":"bet"}
function render(){
 document.getElementById("games").textContent=valueGames.length;document.getElementById("markets").textContent=valueGames.length;document.getElementById("edges").textContent=valueGames.filter(x=>x.status==="WATCH").length;
 document.getElementById("valueTable").innerHTML=valueGames.map((g,i)=>`<tr data-i="${i}"><td><b>${g.matchup}</b></td><td>${g.market}</td><td>${g.open}</td><td>${g.current}</td><td>${g.adjustment}</td><td>${g.signal}</td><td class="${cls(g.status)}">${g.status}</td></tr>`).join("");
 document.querySelectorAll("#valueTable tr").forEach(r=>r.onclick=()=>showBreakdown(+r.dataset.i));
 document.getElementById("injuryTable").innerHTML=injuries.map(x=>`<tr><td><b>${x.team}</b></td><td>${x.player}</td><td>${x.pos}</td><td>${x.status}</td><td>${x.replacement}</td><td>${x.impact}</td><td>${x.treatment}</td></tr>`).join("");
 document.getElementById("trendTable").innerHTML=trends.map(x=>`<tr><td><b>${x[0]}</b></td><td>${x[1]}</td><td>${x[2]}</td><td>${x[3]}</td></tr>`).join("");
 document.getElementById("features").innerHTML=featureData.map(f=>`<div class="feature"><div><span>${f[0]}</span><b>${f[1]}</b></div><div class="bar"><i style="width:${f[1]}%"></i></div></div>`).join("");showBreakdown(0);
}
function showBreakdown(i){const g=valueGames[i];document.getElementById("breakdown").innerHTML=`<h3>${g.matchup}</h3><div class="detailgrid"><div><span>Market</span><b>${g.market}</b></div><div><span>Line move</span><b>${g.open} → ${g.current}</b></div><div><span>Primary signal</span><b>${g.signal}</b></div><div><span>Status</span><b class="${cls(g.status)}">${g.status}</b></div></div><p class="muted">${g.note}</p>`}
document.querySelectorAll(".tab").forEach(b=>b.onclick=()=>{document.querySelectorAll(".tab,.tabpage").forEach(x=>x.classList.remove("active"));b.classList.add("active");document.getElementById(b.dataset.tab).classList.add("active")});document.getElementById("refresh").onclick=render;render();

const anyaExamples=[
 {matchup:"TEN @ NYG",off:6.8,allowed:7.2,diff:0.4,net:1.3,signal:"DOG WATCH"},
 {matchup:"NYJ @ DET",off:6.4,allowed:6.0,diff:0.4,net:0.6,signal:"WATCH"},
 {matchup:"WAS @ SEA",off:5.7,allowed:5.4,diff:0.3,net:-0.5,signal:"PASS"}
];
const dogExamples=[
 {team:"TEN",market:"+2.5 / +ML",anya:"+1.30",epa:"Positive",injury:"Opponent QB downgrade",splits:"+23 pts",move:"Toward TEN",status:"VALUE WATCH"},
 {team:"NYJ",market:"+6.5",anya:"+0.60",epa:"Positive",injury:"Neutral",splits:"Monitor",move:"Toward NYJ",status:"WATCH"},
 {team:"WAS",market:"+7.0",anya:"-0.50",epa:"Mixed",injury:"QB concern",splits:"Monitor",move:"Against WAS",status:"PASS"}
];
function renderAnyaModule(){
 const a=document.getElementById("anyaTable");
 if(a)a.innerHTML=anyaExamples.map(r=>`<tr><td>${r.matchup}</td><td>${r.off.toFixed(1)}</td><td>${r.allowed.toFixed(1)}</td><td class="${r.diff>=0?'positive':'negative'}">${r.diff>=0?'+':''}${r.diff.toFixed(1)}</td><td class="${r.net>=0?'positive':'negative'}">${r.net>=0?'+':''}${r.net.toFixed(1)}</td><td><strong>${r.signal}</strong></td></tr>`).join("");
 const d=document.getElementById("dogScanner");
 if(d)d.innerHTML=dogExamples.map(r=>`<tr><td><strong>${r.team}</strong></td><td>${r.market}</td><td class="${r.anya.startsWith('+')?'positive':'negative'}">${r.anya}</td><td>${r.epa}</td><td>${r.injury}</td><td>${r.splits}</td><td>${r.move}</td><td><strong>${r.status}</strong></td></tr>`).join("");
}
if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",renderAnyaModule);else renderAnyaModule();

const fullSlate=[["KC @ MIA", "KC -667", "KC -10.5", "45.0", "KC 25.6 / MIA 16.8"], ["CAR @ CLE", "CAR -163", "CAR -2.5", "42.5", "CAR 22 / CLE 21"], ["TEN @ NYG", "TEN +137", "TEN +2.5", "40.5", "NYG 21 / TEN 20"], ["NE @ JAX", "JAX ~-140", "JAX -2.5", "44.5", "JAX 23 / NE 20"], ["LAC @ BUF", "BUF ~-330", "BUF -7.5", "49.5", "BUF 28 / LAC 20"], ["NYJ @ DET", "DET ~-290", "DET -6.5", "47.5", "DET 28 / NYJ 20"], ["HOU @ IND", "HOU ~-140", "IND +2.5", "43.5", "IND 24 / HOU 23"], ["SEA @ WAS", "SEA ~-330", "WAS +7.5", "40.5", "SEA 27 / WAS 20"], ["CIN @ PIT", "CIN ~-180", "PIT +3.5", "42.5", "PIT 24 / CIN 23"], ["ARI @ SF", "SF ~-430", "SF -8.5", "47.5", "SF 28 / ARI 17"], ["MIN @ TB", "MIN ~-120", "MIN -1.5", "42.5", "MIN 24 / TB 20"], ["LV @ NO", "NO ~-180", "NO -3.5", "43.5", "NO 24 / LV 17"], ["BAL @ DAL", "BAL ~-145", "BAL -2.5", "52.5", "BAL 27 / DAL 24"], ["LAR @ DEN", "LAR ~-140", "DEN +2.5", "44.5", "LAR 23 / DEN 21"], ["PHI @ CHI", "PHI ~-210", "CHI +4.5", "41.5", "CHI 24 / PHI 20"]];
const plusPropWatch=[
 {player:"CeeDee Lamb",game:"BAL @ DAL",market:"Anytime TD",price:"PLUS-ODDS WATCH",why:"Elite red-zone role; Week 3 plus-price TD markets are specifically highlighted by current prop coverage."},
 {player:"Travis Kelce",game:"KC @ MIA",market:"Anytime TD",price:"PLUS-ODDS WATCH",why:"High-leverage red-zone usage in a game where Kansas City is a large favorite."},
 {player:"J.K. Dobbins",game:"LAR @ DEN",market:"Rushing volume / alt market",price:"PLUS-ODDS WATCH",why:"Use recent workload, rush EPA, opponent run efficiency and price before qualifying."},
 {player:"Isaiah Likely",game:"BAL @ DAL",market:"Receptions / TD",price:"PLUS-ODDS WATCH",why:"Role-based candidate; qualify only if routes/targets and available plus price clear the model threshold."}
];
function marketRows(kind){
 const idx=kind==="moneyline"?1:kind==="spread"?2:3;
 const label=kind==="moneyline"?"Moneyline":kind==="spread"?"Spread":"Game total";
 return `<div class="market-grid">${fullSlate.map(g=>`<div class="market-row"><strong>${g[0]}</strong><div><span>${label}</span><strong>${g[idx]}</strong></div><div><span>Score benchmark</span><strong>${g[4]}</strong></div><div><span>ANY/A</span><strong>Pipeline</strong></div><div><span>Injury + splits</span><strong>Pipeline</strong></div></div>`).join("")}</div>`;
}
function teamTotals(){
 return `<div class="market-grid">${fullSlate.map(g=>`<div class="market-row"><strong>${g[0]}</strong><div><span>Team total market</span><strong>MODEL WATCH</strong></div><div><span>Game total</span><strong>${g[3]}</strong></div><div><span>Inputs</span><strong>ANY/A + EPA + injuries</strong></div><div><span>Status</span><strong>Await live TT price</strong></div></div>`).join("")}</div>`;
}
function props(){
 return `<div>${plusPropWatch.map(p=>`<div class="watch-card"><h3>${p.player} • ${p.game}</h3><p><span class="plus">${p.price}</span> — ${p.market}</p><p>${p.why}</p><p class="source-note">Qualification rule: player form + role/usage + matchup efficiency + injury context + model probability must beat the available implied probability.</p></div>`).join("")}</div>`;
}
function renderMarket(kind){
 const el=document.getElementById("marketContent"); if(!el)return;
 el.innerHTML=kind==="teamtotal"?teamTotals():kind==="props"?props():marketRows(kind);
 document.querySelectorAll(".market-tab").forEach(b=>b.classList.toggle("active",b.dataset.market===kind));
}
document.querySelectorAll(".market-tab").forEach(b=>b.addEventListener("click",()=>renderMarket(b.dataset.market)));
renderMarket("moneyline");

const dislocationWatch = [
 {team:"TEN",game:"TEN @ NYG",market:"+2.5 / +137 ML",type:"dog",anya:"ANY/A engine",epa:"Efficiency check",injury:"NYG QB change",splits:"Track bets vs $",move:"Open → current",reason:"Plus-money underdog with a major opponent QB adjustment. V2.4 flags it for fair-price testing instead of assuming the home favorite is superior."},
 {team:"PIT",game:"CIN @ PIT",market:"+3.5 / +161 ML",type:"dog",anya:"ANY/A check",epa:"Efficiency check",injury:"Current report",splits:"Track bets vs $",move:"Crossed key 3",reason:"The +3.5 key number and plus-money ML create a market-dislocation test. It only graduates if efficiency and injury-adjusted fair price support Pittsburgh."},
 {team:"TB",game:"MIN @ TB",market:"+1.5 / +112 ML",type:"dog",anya:"ANY/A check",epa:"Efficiency check",injury:"Current report",splits:"Track bets vs $",move:"Near pick'em",reason:"Small home underdog with a plus-money price. The model tests whether underlying efficiency is closer to even than the market probability implies."},
 {team:"DAL",game:"BAL @ DAL",market:"+3.5 / +146 ML",type:"dog",anya:"ANY/A check",epa:"Efficiency check",injury:"Current report",splits:"Track bets vs $",move:"Key-number watch",reason:"Home dog getting more than a field goal. The scanner requires passing efficiency, pressure and injury context to agree before treating the price as value."},
 {team:"DEN",game:"LAR @ DEN",market:"+2.5 / +127 ML",type:"dog",anya:"ANY/A check",epa:"Efficiency check",injury:"Current report",splits:"Track bets vs $",move:"Market watch",reason:"Home plus-money side. V2.4 compares the sportsbook probability with the trained fair probability rather than automatically selecting the road favorite."}
];
const overratedWatch=[
 {team:"NYG",game:"TEN @ NYG",market:"Favorite vs TEN",reason:"Opponent QB narrative and team record can obscure efficiency. Test whether the favorite price still makes sense after all QB/injury adjustments."},
 {team:"CIN",game:"CIN @ PIT",market:"-3.5",reason:"Line moved through the key number 3. The model checks whether price discovery has consumed the original edge."},
 {team:"BAL",game:"BAL @ DAL",market:"-3.5",reason:"Strong team reputation can command a premium. Compare fair margin with the current road-favorite price."}
];
function dislocationCard(r){
 return `<div class="dislocation-card"><div class="topline"><h3>${r.team} • ${r.game}</h3><span class="tag-dog">${r.market}</span></div><p>${r.reason}</p>
 <div class="signal-strip"><div><span>ANY/A</span><strong>${r.anya}</strong></div><div><span>EPA</span><strong>${r.epa}</strong></div><div><span>Injuries</span><strong>${r.injury}</strong></div><div><span>Bet vs Money</span><strong>${r.splits}</strong></div><div><span>Line</span><strong>${r.move}</strong></div></div>
 <div class="signal-strip"><div><span>Model fair line</span><strong class="training">TRAINING</strong></div><div><span>Model win %</span><strong class="training">TRAINING</strong></div><div><span>Market implied</span><strong>Calculated from odds</strong></div><div><span>Pricing edge</span><strong class="training">TRAINING</strong></div><div><span>Verdict</span><strong>WATCH</strong></div></div></div>`;
}
function renderDislocation(view){
 const el=document.getElementById("dislocationContent"); if(!el)return;
 if(view==="undervalued"||view==="dogs") el.innerHTML=dislocationWatch.map(dislocationCard).join("");
 else if(view==="overrated") el.innerHTML=overratedWatch.map(r=>`<div class="dislocation-card"><div class="topline"><h3>${r.team} • ${r.game}</h3><span class="tag-fav">${r.market}</span></div><p>${r.reason}</p><div class="signal-strip"><div><span>Fair line</span><strong class="training">TRAINING</strong></div><div><span>ANY/A</span><strong>Check</strong></div><div><span>EPA</span><strong>Check</strong></div><div><span>Market premium</span><strong>Test</strong></div><div><span>Status</span><strong>OVERRATED WATCH</strong></div></div></div>`).join("");
 else el.innerHTML=`<div class="method-grid">
  <div><strong>1. Establish team quality</strong><p>Pregame ANY/A differential, EPA/play, success rate, explosive plays, pressure/sack efficiency, opponent strength and rolling form.</p></div>
  <div><strong>2. Adjust the matchup</strong><p>QB and injuries, home field, rest/travel, weather, trenches and expected game script.</p></div>
  <div><strong>3. Price the market</strong><p>Convert ML to implied probability, remove vig, compare opening/current spread, bet % vs money %, and identify movement through key numbers.</p></div>
  <div><strong>4. Detect dislocation</strong><p>Rank the gap between trained fair price and sportsbook price. Underdogs and plus-money teams get surfaced, but never receive a fake edge simply for being dogs.</p></div>
 </div>`;
 document.querySelectorAll(".dislocation-tab").forEach(b=>b.classList.toggle("active",b.dataset.view===view));
}
document.querySelectorAll(".dislocation-tab").forEach(b=>b.addEventListener("click",()=>renderDislocation(b.dataset.view)));
renderDislocation("undervalued");

const dukeUpsetFeatures={
 active:["dog_home","grass","outdoors","late_season","opp_dome_team","opp_cold_team","playoffs","spread","late_season_x_opp_dome"],
 testOnly:["div_game","early_game","late_game","sunday_game"],
 validationRule:"pregame_only_walk_forward"
};
// V2.5 architecture: these contextual features are inputs to a separate upset-context
// logistic model. Their learned coefficients must come from our own chronological
// training/backtest rather than hard-coding coefficients from the historical article.
