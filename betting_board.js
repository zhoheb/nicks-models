// V5.0 Betting Board tab. Reads /api/betting-board (cached odds only, no Odds API credits).
(function(){
 const esc=x=>String(x??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const pct=x=>x==null?'—':(100*x).toFixed(1)+'%';
 const ml=x=>x==null?'—':(x>0?'+':'')+Math.round(x);
 const vol=x=>`<span class="${x>1.02?'bb-up':x<.98?'bb-down':''}">×${Number(x).toFixed(2)}</span>`;
 const gradeBadge=g=>`<span class="bb-grade bb-g${g}" title="Grade ${g} of 5 (5 = best, 1 = riskiest)">${g}<small>/5</small></span>`;
 window.bbGradeBadge=gradeBadge;
 const money=x=>x==null?'—':'$'+Number(x).toFixed(0);
 const DEFAULT_BOOKS=['fanduel','draftkings','betmgm','williamhill_us','betrivers','fanatics','espnbet','hardrockbet','novig','prophetx','kalshi','polymarket_us'];
 const KEY='bb_settings_v1';
 let loaded=false,lastBooks=[];
 function settings(){let s={};try{s=JSON.parse(localStorage.getItem(KEY)||'{}')}catch(e){}return {bankroll:1000,kelly:.25,model_weight:.15,prop_model_weight:.35,min_ev:.02,max_bet:.03,books:DEFAULT_BOOKS,...s}}
 function save(s){try{localStorage.setItem(KEY,JSON.stringify(s))}catch(e){}}
 function readForm(){const v=id=>document.getElementById(id).value;return {bankroll:+v('bbbank')||1000,kelly:+v('bbkelly'),model_weight:+v('bbmodel')/100,prop_model_weight:+v('bbpmodel')/100,min_ev:+v('bbminev')/100,max_bet:+v('bbmax')/100,
   books:[...document.querySelectorAll('#bbbooks input:checked')].map(x=>x.value)}}
 function fillForm(s){const set=(id,x)=>{document.getElementById(id).value=x};set('bbbank',s.bankroll);set('bbkelly',s.kelly);set('bbmodel',Math.round(s.model_weight*100));set('bbpmodel',Math.round(s.prop_model_weight*100));set('bbminev',+(s.min_ev*100).toFixed(1));set('bbmax',+(s.max_bet*100).toFixed(1))}
 function bookBoxes(s,books){
  const keys=[...new Set([...DEFAULT_BOOKS,...books.map(b=>b.key)])];
  const title=k=>(books.find(b=>b.key===k)||{}).book||k;
  document.getElementById('bbbooks').innerHTML=keys.map(k=>`<label><input type="checkbox" value="${esc(k)}" ${s.books.includes(k)?'checked':''}> ${esc(title(k))}</label>`).join('');
  document.querySelectorAll('#bbbooks input').forEach(x=>x.onchange=()=>{save(readForm());load()});
 }
 async function load(){
  const status=document.getElementById('bbstatus');if(!status)return;
  const s=settings();
  status.textContent='Loading cached odds and the football model…';
  const q=new URLSearchParams({bankroll:s.bankroll,kelly:s.kelly,model_weight:s.model_weight,prop_model_weight:s.prop_model_weight,min_ev:s.min_ev,max_bet:s.max_bet,books:s.books.join(','),use_model:document.getElementById('bbusemodel').checked?'1':'0'});
  try{
   const r=await fetch('/api/betting-board?'+q,{cache:'no-store'}),res=await r.json(),d=res.data||{};
   if(!res.ok)throw Error(res.message||('HTTP '+r.status));
   if(d.status!=='CACHED'){status.innerHTML=`<b>No cached game odds.</b> Run <code>python3 backend/update_odds.py</code> in Terminal first (about 3 credits).`;document.getElementById('bbrows').innerHTML='';return}
   const age=d.odds_fetched_at?Math.round((Date.now()-Date.parse(d.odds_fetched_at))/60000):null;
   status.innerHTML=`Odds pulled <b>${age==null?'?':age<90?age+' min':Math.round(age/60)+' h'} ago</b> · ${d.games} upcoming games · ${esc(d.model_note)}${d.prop_note?' · '+esc(d.prop_note):''}${d.missing_sharp?.length?` · <span class="bb-warn">Not returned for these games: ${d.missing_sharp.map(esc).join(', ')}</span>`:''}${age>180?' · <span class="bb-warn">Prices are stale: re-pull before betting.</span>':''}`;
   if(d.profit_rules&&d.settings){s.kelly=d.settings.kelly_fraction;s.max_bet=d.settings.max_bet_pct;status.innerHTML+=` · <b>${esc(d.profit_rules_note||'')}</b>`}
   const bets=d.bets||[],n=bets.filter(b=>b.verdict==='BET').length;
   document.getElementById('bbsummary').innerHTML=`<article><small>BETS</small><b>${n}</b><span>${bets.filter(b=>b.verdict==='BET'&&b.grade>=4).length} graded 4-5 · ${bets.length-n} leans${d.tier_size?`<br>up to ${d.tier_size} per grade · odds ${(d.price_range||[])[0]??''} to +${(d.price_range||[])[1]??''}`:''}</span></article><article><small>TOTAL STAKE</small><b>${money(d.total_stake)}</b><span>${pct(d.total_stake/(s.bankroll||1))} of bankroll</span></article><article><small>SIZING</small><b>${s.kelly===1?'Full':s.kelly===.5?'Half':s.kelly===.25?'Quarter':s.kelly===.125?'Eighth':s.kelly} Kelly</b><span>cap ${pct(s.max_bet)} per bet</span></article>`;
   const tc=d.tier_counts||{},tiers=b=>`<tr class="bb-tier"><td colspan="9">${gradeBadge(b.grade)} <b>${tc[b.grade]??''} picks</b> <small>${['','long shots and thin edges','small edges','solid value','strong value, wins often','best value + most likely to win'][b.grade]}</small></td></tr>`;
   document.getElementById('bbrows').innerHTML=bets.length?bets.map((b,i)=>`${i===0||bets[i-1].grade!==b.grade?tiers(b):''}<tr class="${b.verdict==='BET'?'':'bb-lean'}"><td>${gradeBadge(b.grade)}<br><b class="bb-v bb-${b.verdict}">${b.verdict}</b>${b.win_prob!=null?`<br><small>${pct(b.win_prob)} to win</small>`:''}</td><td><b>${esc(b.bet)}</b><br><small>${esc(b.game)}</small></td><td><b>${ml(b.price)}</b><br><small>${esc(b.book)}</small></td><td>${ml(b.market_fair_odds)}<br><small>${pct(b.market_fair_prob)}</small></td><td>${b.model_prob==null?'—':pct(b.model_prob)}${b.projection!=null?`<br><small>proj ${Number(b.projection).toFixed(1)}</small>`:''}</td><td><b>${pct(b.ev)}</b></td><td>×${Number(b.multiplier).toFixed(2)}${b.all_sharp_ev?' <span class="bb-tag">ALL SHARP +EV</span>':''}${b.crossed?' <span class="bb-tag">CROSSED</span>':''}</td><td>${b.verdict==='BET'?`<b>${money(b.stake)}</b><br><small>${pct(b.stake_pct)}</small>`:'<small>no bet</small>'}</td><td><small>${b.why.map(esc).join('<br>')}</small></td></tr>`).join(''):'<tr><td colspan="9">No price beats the sharp fair line right now. PASS.</td></tr>';
   document.getElementById('bbscript').innerHTML=(d.game_script||[]).map(g=>`<tr><td><b>${esc(g.team)}</b></td><td>${esc(g.opponent)}</td><td>${g.expected_margin>0?'+':''}${g.expected_margin}<br><small>${esc(g.source)}</small></td><td>${esc(g.team_points)}</td><td>${g.season_avg_margin>0?'+':''}${g.season_avg_margin}<br><small>${g.games_in_baseline} games</small></td><td>${pct(g.pass_rate)}</td><td>${vol(g.pass_mult)}</td><td>${vol(g.rush_mult)}</td><td>${esc(g.label)}</td></tr>`).join('')||'<tr><td colspan="9">No game lines cached yet.</td></tr>';
   lastBooks=d.books||[];bookBoxes(s,lastBooks);
   document.getElementById('bbbookrows').innerHTML=lastBooks.map(b=>`<tr><td><b>${esc(b.book)}</b></td><td>${b.sharp?'<span class="bb-tag">SHARP</span>':'soft'}${b.exchange?' <span class="bb-tag">EXCHANGE</span>':''}</td><td>${Number(b.weight).toFixed(2)}</td><td>${pct(b.avg_hold)}</td><td>${b.markets}</td></tr>`).join('');
   loaded=true;
  }catch(e){status.textContent='Betting board error: '+e.message}
 }
 function init(){
  const s=settings();fillForm(s);bookBoxes(s,[]);
  ['bbbank','bbkelly','bbmodel','bbpmodel','bbminev','bbmax'].forEach(id=>document.getElementById(id).onchange=()=>{save(readForm());load()});
  document.getElementById('bbusemodel').onchange=load;
  document.getElementById('bbrefresh').onclick=load;
  document.querySelector('[data-p="betboard"]')?.addEventListener('click',()=>{if(!loaded)load()});
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
