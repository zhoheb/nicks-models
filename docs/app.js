const Q=s=>document.querySelector(s),A=s=>document.querySelectorAll(s);A('.tab').forEach(b=>b.onclick=()=>{A('.tab').forEach(x=>x.classList.remove('active'));A('.page').forEach(x=>x.classList.remove('active'));b.classList.add('active');Q('#'+b.dataset.p).classList.add('active')});
async function api(p){let r=await fetch(p,{cache:'no-store'});return r.json()}
const pct=x=>x==null?'—':(100*x).toFixed(1)+'%';
function gameCards(gs){if(!gs?.length)return '<article class="card"><h3>No upcoming games</h3></article>';return gs.map(g=>`<article class="card gameclean"><div class="cardtop"><div><h3>${g.away} @ ${g.home}</h3><span class="price">${g.date||''} ${g.time||''}</span></div><span class="tag">${g.confidence||'NO BET'}</span></div><div class="metrics"><div><small>MODEL PICK</small><b>${g.model_pick||'NO ML BET'}</b>${g.market_ml!=null?`<span>${american(g.market_ml)} • edge ${pct(g.probability_edge)}</span>`:'<span>Market edge not verified</span>'}</div><div><small>PROJECTED SCORE</small><b>${g.away} ${g.projected_away??'—'} – ${g.home} ${g.projected_home??'—'}</b></div><div><small>PROJECTED WINNER</small><b>${g.projected_winner||'—'}</b><span>${pct(g.winner_probability)}</span></div><div><small>FAIR MONEYLINE</small><b>${g.away} ${american(g.away_fair_ml)} • ${g.home} ${american(g.home_fair_ml)}</b></div></div><details><summary>Why / model detail</summary><p class="note">Home win ${pct(g.home_probability)} • Away win ${pct(g.away_probability)}${g.base_fair_home_spread!=null?` • Base spread ${g.base_fair_home_spread>0?'+':''}${g.base_fair_home_spread} • Context ${g.context_adjustment_home_points>=0?'+':''}${g.context_adjustment_home_points??0} home pts`:''}${g.pick_team?` • ${g.pick_team} fair ${american(g.pick_fair_ml)} vs market ${american(g.market_ml)} • ${g.book||''}`:' • No official ML receipt unless the market threshold is cleared.'}</p>${g.context_reasons?.length?`<p class="note"><b>Context:</b> ${g.context_reasons.join(' • ')}</p>`:''}</p></details></article>`).join('')}
function receiptMetrics(s){return `<div><small>RECORD</small><b>${s?.record||'0-0'}</b></div><div><small>UNITS</small><b>${s?.units??0}</b></div><div><small>ROI</small><b>${s?.roi==null?'—':pct(s.roi)}</b></div><div><small>WIN RATE</small><b>${s?.win_rate==null?'—':pct(s.win_rate)}</b></div><div><small>AVG CLV</small><b>${s?.avg_clv_probability==null?'—':pct(s.avg_clv_probability)}</b></div><div><small>OFFICIAL PICKS</small><b>${s?.official_picks??0}</b></div>`}
function receiptRows(rs){if(!rs?.length)return '<tr><td colspan="12">No official moneyline picks recorded yet.</td></tr>';return rs.map(r=>`<tr><td>${r.game_date||'—'}</td><td><b>${r.away} @ ${r.home}</b></td><td>${r.selection} ML</td><td>${pct(r.model_probability)}</td><td>${american(r.fair_ml)}</td><td>${american(r.market_ml)}</td><td>${pct(r.probability_edge)}</td><td>${r.strength_label||'—'}</td><td>${american(r.closing_ml)}</td><td>${r.result||'OPEN'}</td><td>${r.profit_units==null?'—':Number(r.profit_units).toFixed(2)}</td><td>${r.clv_probability==null?'—':pct(r.clv_probability)}</td></tr>`).join('')}
function totalRows(gs){return gs.flatMap(g=>[{t:g.home,p:g.projected_home},{t:g.away,p:g.projected_away}]).map(x=>`<tr><td><b>${x.t}</b></td><td>API KEY</td><td>${x.p}</td><td>—</td><td>—</td><td>football model + opponent form</td><td class="good">CALCULATED</td></tr>`).join('')}
let ALL_PROPS=[],PROP_FILTER='all';
function propMatch(x,f){
 if(f==='all')return true;
 if(f==='passing')return x.market.startsWith('passing_');
 if(f==='rushing')return x.market.startsWith('rushing_');
 if(f==='receiving')return x.market==='receiving_yards'||x.market==='receptions'||x.market==='receiving_tds';
 if(f==='td')return x.market.endsWith('_tds');
 if(f==='edge')return x.edge!=null;
 if(f==='plus')return (x.over_odds>100||x.under_odds>100);
 return true;
}
function propCards(ps,f=PROP_FILTER){let shown=ps.filter(x=>propMatch(x,f)).sort((a,b)=>{if(a.edge!=null||b.edge!=null)return Math.abs(b.edge||0)-Math.abs(a.edge||0);return (b.projection||0)-(a.projection||0)}).slice(0,60);if(!shown.length)return '<article class="card"><h3>No props in this filter</h3><p class="note">The feed may not currently contain this market. No demo props are inserted.</p></article>';return shown.map(x=>`<article class="card"><div class="cardtop"><div><h3>${x.player}</h3><span class="price">${x.market.replaceAll('_',' ')} • ${x.team}${x.opponent?' vs '+x.opponent:''}${x.position?' • '+x.position:''}${x.injury_status?' • '+x.injury_status:''}</span></div><span class="tag ${x.edge!=null?'':'orange'}">${x.evidence_quality||x.status}</span></div><div class="metrics"><div><small>Projection</small><b>${x.projection}</b>${x.baseline!=null?`<span>base ${x.baseline} · D ×${Number(x.defense_factor??1).toFixed(2)} · script ×${Number(x.script_factor??1).toFixed(2)}</span>`:''}</div><div><small>Book line</small><b>${x.line??'WAITING ODDS'}</b></div><div><small>Over</small><b>${x.over_probability==null?'—':pct(x.over_probability)}</b></div><div><small>Edge</small><b>${x.edge==null?'—':((x.edge>0?'+':'')+(100*x.edge).toFixed(1)+'%')}</b></div></div><p class="note">${(x.evidence||[]).slice(0,5).join(' • ')||'Recent opportunity/efficiency baseline'}</p>${x.book?`<p class="note"><b>${x.book}</b> • Over ${x.over_odds} / Under ${x.under_odds}</p>`:''}</article>`).join('')}
function renderProps(){Q('#propcards').innerHTML=propCards(ALL_PROPS,PROP_FILTER)}
let ALL_BEST_BETS=[],STRENGTH_FILTER='all';
function strengthMatch(b,f){
 let x=b.strength_score||0;
 if(f==='strong')return x>=80;
 if(f==='moderate')return x>=65&&x<80;
 if(f==='weaker')return x<65;
 return true;
}
function bestBetCards(bs,f=STRENGTH_FILTER){
 let shown=bs.filter(b=>strengthMatch(b,f)).sort((a,b)=>(b.strength_score||0)-(a.strength_score||0));
 if(!shown.length)return '<article class="card"><h3>PASS</h3><p class="note">No current qualified bet is in this strength tier.</p></article>';
 return shown.map((b,i)=>{
   let c=b.strength_components||{};
   let parts=Object.entries(c).map(([k,v])=>`${k.replaceAll('_',' ')} ${v}`).join(' • ');
   return `<article class="card"><div class="cardtop"><div><h3>#${i+1} ${b.selection}</h3><span class="price">${b.type} • ${b.game}</span></div><span class="tag">${b.strength_label||'RANKED'} ${b.strength_score??'—'}/100</span></div><div class="metrics"><div><small>Strength</small><b>${b.strength_score??'—'}/100</b></div><div><small>Book</small><b>${b.book||'—'}</b></div><div><small>Price</small><b>${b.price??'—'}</b></div><div><small>${b.type==='PROP'?'Prob. edge':'Model edge'}</small><b>${b.type==='PROP'?pct(b.probability_edge):(b.edge_points+' pts')}</b></div></div><p class="note">${b.model} • ${b.reason}</p><p class="note"><b>Evidence:</b> ${parts||'limited'}</p>${b.strength_detail?`<p class="note"><b>Signal stack:</b> ${b.strength_detail.signals_agree}/${b.strength_detail.signals_available} available signals agree • variance ${b.strength_detail.variance||'—'}</p>`:''}${b.strength_detail?.supporting_signals?.length?`<p class="note"><b>For:</b> ${b.strength_detail.supporting_signals.join(' • ')}</p>`:''}${b.strength_detail?.conflicting_signals?.length?`<p class="note"><b>Against:</b> ${b.strength_detail.conflicting_signals.join(' • ')}</p>`:''}${(b.penalties||[]).length?`<p class="note"><b>Risk flags:</b> ${b.penalties.join(' • ')}</p>`:''}${b.strength_detail?.data_unavailable?.length?`<p class="note"><b>Data unavailable:</b> ${b.strength_detail.data_unavailable.join(' • ')}</p>`:''}</article>`;
 }).join('');
}
function renderBestBets(){let el=Q('#bestbetcards');if(el)el.innerHTML=bestBetCards(ALL_BEST_BETS,STRENGTH_FILTER)}

function american(x){if(x==null)return '—';return x>0?'+'+x:String(x)}
function fairBoard(d){
 let gs=d?.games||[], sb=d?.sportsbook||{};
 if(!gs.length)return '<p class="note">No upcoming model game found.</p>';
 let marketEvents=sb.ok?(sb.data||[]):[];
 return gs.map(g=>{
   let ev=marketEvents.find(e=>(e.home_team||'').includes(g.home)||(e.away_team||'').includes(g.away));
   let fd='FanDuel market unavailable';
   if(ev){
     let b=(ev.bookmakers||[])[0], ms=b?.markets||[];
     let sp=ms.find(m=>m.key==='spreads'), ml=ms.find(m=>m.key==='h2h'), tot=ms.find(m=>m.key==='totals');
     let fmt=m=>(m?.outcomes||[]).map(o=>`${o.name} ${o.point??''} ${american(o.price)}`).join(' • ');
     fd=`<b>FanDuel:</b> ${fmt(sp)}<br>${fmt(ml)}<br>${fmt(tot)}`;
   }
   return `<div class="card"><h3>${g.away} @ ${g.home}</h3><div class="metrics">
   <div><small>${g.away} fair spread</small><b>${g.away_fair_spread>0?'+':''}${g.away_fair_spread}</b></div>
   <div><small>${g.home} fair spread</small><b>${g.home_fair_spread>0?'+':''}${g.home_fair_spread}</b></div>
   <div><small>${g.away} win / fair ML</small><b>${pct(g.away_win_prob)} / ${american(g.away_fair_moneyline)}</b></div>
   <div><small>${g.home} win / fair ML</small><b>${pct(g.home_win_prob)} / ${american(g.home_fair_moneyline)}</b></div>
   <div><small>Projected score</small><b>${g.away} ${g.projected_away} – ${g.home} ${g.projected_home}</b></div>
   <div><small>Projected total</small><b>${g.projected_total}</b></div></div><p class="note">${fd}</p></div>`;
 }).join('');
}
function rawPropBoard(d){
 let rows=d?.rows||[];
 if(!rows.length)return `<p class="note">${d?.status||'NO DATA'}${d?.message?' • '+d.message:''}. Add ODDS_API_KEY to backend/.env for live FanDuel props.</p>`;
 let banner=d?.source?`<p class="note"><strong>${d.status||'PROP BOARD'}</strong> • ${d.source}${d.message?' • '+d.message:''}</p>`:'';
 let groups={};
 rows.forEach(r=>{let k=r.market; (groups[k]??=[]).push(r)});
 return banner+Object.entries(groups).map(([m,rs])=>`<h3>${m.replaceAll('_',' ')}</h3><div class="scroll"><table><thead><tr><th>Player</th><th>Side</th><th>Line</th><th>Price</th><th>Book</th></tr></thead><tbody>${rs.slice(0,80).map(r=>`<tr><td>${r.player||'—'}</td><td>${r.side}</td><td>${r.line??'—'}</td><td>${r.price==null?'—':american(r.price)}</td><td>${r.book}</td></tr>`).join('')}</tbody></table></div>`).join('');
}
function splitsBoard(d){
 let x=d||{},rows=x.data||[];
 if(!rows.length)return `<p class="note">${x.status||'UNAVAILABLE'}${x.message?' • '+x.message:''}</p>`;
 return `<div class="scroll"><table><thead><tr><th>Team</th><th>Spread</th><th>Money %</th><th>Bet %</th><th>ML</th><th>ML Money %</th><th>ML Bet %</th></tr></thead><tbody>${rows.map(r=>`<tr><td>${r.team}</td><td>${r.spread}</td><td>${r.spread_money_pct}</td><td>${r.spread_bet_pct}</td><td>${r.moneyline}</td><td>${r.ml_money_pct}</td><td>${r.ml_bet_pct}</td></tr>`).join('')}</tbody></table></div><p class="note">${x.source||''}</p>`;
}

function ago(iso){if(!iso)return 'not yet';let d=(Date.now()-new Date(iso).getTime())/1000;if(d<90)return Math.max(0,Math.round(d))+' sec ago';if(d<5400)return Math.round(d/60)+' min ago';return Math.round(d/3600)+' hr ago'}
function epochAgo(x){if(!x)return 'not yet';return ago(new Date(x*1000).toISOString())}
function statusHTML(s){let lf=s.live_features||{},m=s.model||{},o=s.odds||{},a=s.availability||{},w=s.weather||{};return `<div><b>LIVE FOOTBALL FEATURES</b><p>2026 through completed Week <strong>${lf.latest_completed_week_in_features??'—'}</strong> • refreshed ${epochAgo(lf.feature_cache_refreshed_at_epoch)} • auto refresh every ${Math.round((s.football_feature_refresh_seconds||900)/60)} min</p></div><div><b>SPORTSBOOK ODDS</b><p>${o.configured?'API configured':'API key missing'} • last request ${ago(o.last_requested)} • dashboard polls every ${s.dashboard_refresh_seconds||60} sec</p></div><div><b>MODEL COEFFICIENTS</b><p>trained ${m.coefficients_trained_on||'—'} • validated ${m.validation_season||'—'} • tested ${m.test_season||'—'} • ${m.automatic_coefficient_retraining?'auto retrain ON':'fixed coefficients'}</p></div><div><b>INJURY / WEATHER</b><p>availability: ${a.mode||'—'} (${ago(a.last_file_change)}) • weather: ${w.mode||'—'}</p></div>`}

function allPropRows(rows){if(!rows?.length)return '<tr><td colspan="10">No player projections available.</td></tr>';return rows.slice().sort((a,b)=>(a.player||'').localeCompare(b.player||'')||(a.market||'').localeCompare(b.market||'')).map(x=>`<tr><td><b>${x.player}</b><small>${x.team||''} ${x.position||''}</small></td><td>${(x.market||'').replaceAll('_',' ')}</td><td><b>${x.projection??'—'}</b>${x.baseline!=null?`<br><small>base ${x.baseline} · D ×${Number(x.defense_factor??1).toFixed(2)} · script ×${Number(x.script_factor??1).toFixed(2)}</small>`:''}</td><td>${x.line??'—'}</td><td>${x.line==null?'—':((x.projection-x.line)>=0?'+':'')+(x.projection-x.line).toFixed(1)}</td><td>${x.over_probability==null?'—':pct(x.over_probability)+' / '+pct(x.under_probability)}</td><td>${x.fair_over_odds??'—'} / ${x.fair_under_odds??'—'}</td><td>${x.over_odds??'—'} / ${x.under_odds??'—'}</td><td>${x.over_ev==null&&x.under_ev==null?'—':`${x.over_ev==null?'—':(x.over_ev*100).toFixed(1)+'%'} / ${x.under_ev==null?'—':(x.under_ev*100).toFixed(1)+'%'}`}</td><td>${x.evidence_quality||'—'}</td></tr>`).join('')}
function rankedPropRows(rows){if(!rows?.length)return '<tr><td colspan="10">No A/B prop edges with verified lines yet.</td></tr>';return rows.map(x=>`<tr><td><b>${x.player}</b><small>${x.team||''}${x.opponent?' vs '+x.opponent:''}${x.injury_status?' • '+x.injury_status:''}</small></td><td>${x.side} ${x.line} ${(x.market||'').replaceAll('_',' ')}</td><td>${x.projection}</td><td>${x.line}</td><td>${pct(x.model_probability)}</td><td>${x.fair_odds??'—'}</td><td>${x.book_odds??'—'}</td><td>${x.ev==null?'PRICE N/A':(x.ev*100).toFixed(1)+'%'}</td><td>${x.strength_score}</td><td><span class="tag">${x.tier}</span></td></tr>`).join('')}

async function refreshLive(){let b=document.querySelector('.mode');try{let h=await api('/api/health'),p=await api('/api/adjusted-predictions'),pp=await api('/api/prop-market-scan'),o=await api('/api/odds'),ds=await api('/api/data-status'),rp=await api('/api/tonight-props'),mp=await api('/api/manual-props'),ap=await api('/api/all-player-predictions'),gb=await api('/api/games-board'),rec=await api('/api/receipts');let pd=p.data||{};let st=ds||{};let dsel=Q('#datastatus');if(dsel)dsel.innerHTML=statusHTML(st);if(b)b.textContent=`V4.8 • NFL ${h.feeds.nflverse} • MODEL ${pd.status||'UNKNOWN'} • ODDS ${h.feeds.odds}`;let n=document.querySelector('.notice');if(n)n.innerHTML=`<b>ENGINE:</b> football model <b>${pd.status||'UNKNOWN'}</b> • props <b>${pp.data?.status||'UNKNOWN'}</b> • odds <b>${o.status||'UNKNOWN'}</b> • ${new Date().toLocaleTimeString()}`;let gs=pd.games||[];let gc=Q('#gamecards');if(gc)gc.innerHTML=gameCards(gb.data?.games||[]);Q('#totalrows').innerHTML=gs.length?totalRows(gs):`<tr><td colspan="7">Train the model first.</td></tr>`;ALL_PROPS=pp.data?.props||[];renderProps();
let apr=ap.data||{};let ar=Q('#allproprows');if(ar)ar.innerHTML=allPropRows(apr.projections||[]);
let rr=Q('#rankedproprows');if(rr)rr.innerHTML=rankedPropRows(apr.best||[]);let rm=Q('#receiptmetrics');if(rm)rm.innerHTML=receiptMetrics(rec.data?.summary||{});let rrows=Q('#receiptrows');if(rrows)rrows.innerHTML=receiptRows(rec.data?.receipts||[]);let rb=Q('#rawprops');if(rb){let live=rp.data||{};let manual=mp.data||{};rb.innerHTML=rawPropBoard((live.rows||[]).length?live:manual);}Q('#edgecards').innerHTML=gs.slice(0,3).map(g=>`<article class="card"><div class="cardtop"><div><h3>${g.away} @ ${g.home}</h3><span class="price">Fair ${g.home} ${g.fair_home_spread>0?'+'+g.fair_home_spread:g.fair_home_spread}</span></div><span class="tag">TRAINED</span></div><div class="metrics"><div><small>Home win</small><b>${pct(g.home_win_prob)}</b></div><div><small>Score</small><b>${g.home} ${g.projected_home} – ${g.away} ${g.projected_away}</b></div><div><small>Total</small><b>${g.projected_total}</b></div></div></article>`).join('')||'<article class="card"><h3>Train historical model to unlock predictions</h3></article>';Q('#feed').innerHTML=`<div class="event"><small>MODEL</small><div><b>${pd.status||'UNKNOWN'}</b><p>2016–23 train • 2024 validate • 2025 test • 2026 forward</p></div><strong>V4.4</strong></div>`;}catch(e){if(b)b.textContent='V4.7 • BACKEND ERROR';console.error(e)}}
Q('#refresh').onclick=refreshLive;
A('.propfilter').forEach(b=>b.onclick=()=>{A('.propfilter').forEach(x=>x.classList.remove('active'));b.classList.add('active');PROP_FILTER=b.dataset.filter;renderProps();});
A('.strengthfilter').forEach(b=>b.onclick=()=>{A('.strengthfilter').forEach(x=>x.classList.remove('active'));b.classList.add('active');STRENGTH_FILTER=b.dataset.strength;renderBestBets();});window.addEventListener('load',()=>{refreshLive();setInterval(refreshLive,60000)});Q('#time').textContent='V4.4';

// V4.8 additive underdog diagnostics: reads existing model and cached odds only.
function udSafe(v){return String(v??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function udPercent(v){return v==null?'—':(Number(v)*100).toFixed(1)+'%';}
function udNum(v,d=2){return v==null?'—':Number(v).toFixed(d);}
function udML(v){return v==null?'—':(v>0?'+':'')+v;}
async function refreshUnderdogLab(){
  const status=Q('#udstatus');if(!status)return;
  try{const response=await api('/api/underdog-lab');if(!response.ok)throw Error(response.message||'Unknown model error');
  const d=response.data;status.textContent=`Model: ${d.model_status} | Odds: ${d.odds_status} | Cached: ${d.odds_cached_at||'none'} | ${d.team_power_rankings.length} teams. These are diagnostic rankings, not validated betting recommendations.`;
  Q('#udmoney').innerHTML=(d.underdog_moneylines||[]).map(x=>`<tr><td>${udSafe(x.game)}</td><td>${udSafe(x.team)}</td><td>${udSafe(x.best_moneyline?.book)}</td><td>${udML(x.best_moneyline?.price)}</td><td>${udPercent(x.model_win_probability)}</td><td>${udPercent(x.market_implied_probability)}</td><td>${udPercent(x.moneyline_expected_roi)}</td><td>${udSafe(x.team_power_rank)}</td></tr>`).join('')||'<tr><td colspan="8">No cached underdog moneylines matched the upcoming model games.</td></tr>';
  Q('#udspread').innerHTML=(d.underdog_spreads||[]).map(x=>`<tr><td>${udSafe(x.game)}</td><td>${udSafe(x.team)}</td><td>${udSafe(x.best_spread?.book)}</td><td>+${udNum(x.best_spread?.line,1)}</td><td>${udNum(x.model_spread,1)}</td><td>${x.model_spread==null?'—':udNum(x.best_spread.line-x.model_spread,1)}</td></tr>`).join('')||'<tr><td colspan="6">No matching cached underdog spreads.</td></tr>';
  Q('#udupsets').innerHTML=(d.upset_watch||[]).map(x=>`<tr><td>${udSafe(x.team)}</td><td>${udSafe(x.game)}</td><td>${udPercent(x.model_win_probability)}</td><td>${udSafe(x.team_power_rank)}</td><td>${udNum(x.opponent_adjusted_epa_advantage,4)}</td></tr>`).join('')||'<tr><td colspan="5">No matched underdogs.</td></tr>';
  Q('#udteams').innerHTML=(d.team_power_rankings||[]).map(x=>`<tr><td>${x.rank}</td><td>${udSafe(x.name)}</td><td>${x.wins}-${x.losses}</td><td>${x.games}</td><td>${udNum(x.opponent_adjusted_epa_strength,4)}</td><td>${udNum(x.off_epa_play,3)}</td><td>${udNum(x.def_epa_play,3)}</td><td>${udNum(x.off_pass_epa,3)}</td><td>${udPercent(x.off_success)}</td><td>${udPercent(x.off_explosive)}</td></tr>`).join('')||'<tr><td colspan="10">No completed nflverse team games available.</td></tr>';
  }catch(e){status.textContent='Underdog Lab error: '+e.message;}
}
Q('[data-p="underdogs"]')?.addEventListener('click',refreshUnderdogLab);

async function refreshMatchupFit(){
 const status=document.getElementById('matchupfitstatus'),body=document.getElementById('matchupfitrows');
 if(!status||!body)return;
 try{
  const response=await fetch('/api/matchup-fit');if(!response.ok)throw Error('HTTP '+response.status);
  const result=await response.json(),data=result.data||{};
  status.textContent=(data.status||'UNKNOWN')+' — '+(data.notes||[]).join(' • ');
  const esc=x=>String(x??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const pct=x=>x==null?'—':(100*x).toFixed(1)+'%';
  body.innerHTML=(data.rows||[]).slice(0,200).map(r=>`<tr><td>${esc(r.player)} (${esc(r.team)})</td><td>${esc(r.opponent)}</td><td>${pct(r.defense_zone_rate)}</td><td>${pct(r.defense_man_rate)}</td><td>${pct(r.defense_blitz_rate)}</td><td>${esc(r.zone_yprr)}</td><td>${esc(r.man_yprr)}</td><td>${esc(r.coverage_weighted_yprr)}</td><td>${esc(r.coverage_yprr_delta)}</td><td>${esc(r.coverage_weighted_tprr)}</td><td>${esc(r.alignment_yprr_allowed)}</td><td>${esc((r.data_flags||[]).join('; '))}</td></tr>`).join('')||'<tr><td colspan="12">No qualified sourced coverage matchups yet.</td></tr>';
 }catch(e){status.textContent='Unable to load matchup fit: '+e.message;}
}
document.querySelector('[data-p="matchupfit"]')?.addEventListener('click',refreshMatchupFit);
