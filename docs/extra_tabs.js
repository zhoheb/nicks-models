// V5.2 1st Quarter and Player Unders tabs. Cached odds only; no Odds API credits.
(function(){
 const esc=x=>String(x??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const pct=x=>x==null?'—':(100*x).toFixed(1)+'%';
 const ml=x=>x==null?'—':(x>0?'+':'')+Math.round(x);
 const money=x=>x==null?'—':'$'+Number(x).toFixed(0);
 const grade=g=>`<span class="bb-grade bb-g${g}" title="Grade ${g} of 5 (5 = best, 1 = riskiest)">${g}<small>/5</small></span>`;
 function q(){let s={};try{s=JSON.parse(localStorage.getItem('bb_settings_v1')||'{}')}catch(e){}
  const p={bankroll:s.bankroll??1000,kelly:s.kelly??.25,min_ev:s.min_ev??.02};if(s.books?.length)p.books=s.books.join(',');return new URLSearchParams(p)}
 const stake=b=>b.verdict==='BET'?`<b>${money(b.stake)}</b><br><small>${pct(b.stake_pct)}</small>`:'<small>no bet</small>';
 const verdict=b=>`${grade(b.grade)}<br><b class="bb-v bb-${b.verdict}">${b.verdict}</b>`;
 const tags=b=>`${b.all_sharp_ev?' <span class="bb-tag">ALL SHARP +EV</span>':''}${b.crossed?' <span class="bb-tag">CROSSED</span>':''}`;
 const age=t=>{if(!t)return '?';const m=Math.round((Date.now()-Date.parse(t))/60000);return m<90?m+' min':Math.round(m/60)+' h'};

 // V5.5: explain an empty tab and give the exact Terminal command.
 const CMD='cd ~/Downloads/nfl_edge_model_v4_8_fixed && source .venv/bin/activate && python3 backend/update_week_extras.py';
 function cover(c,kind){
  if(!c)return '';
  if(!c.game_lines)return `<div class="note"><b>No game lines pulled yet.</b> In Terminal run <code>cd ~/Downloads/nfl_edge_model_v4_8_fixed && source .venv/bin/activate && python3 backend/update_odds.py</code> first.</div>`;
  if(!c.upcoming)return `<div class="note"><b>Your game lines are from games that already started.</b> Pull this week's lines first: <code>cd ~/Downloads/nfl_edge_model_v4_8_fixed && source .venv/bin/activate && python3 backend/update_odds.py</code></div>`;
  const g=c.games,k=kind==='q1'?'q1':'props',have=g.filter(x=>x[k].lines).length,empty=g.filter(x=>x[k].cached&&!x[k].lines).length,none=g.filter(x=>!x[k].cached).length;
  if(have===g.length)return '';
  const what=kind==='q1'?'1st-quarter lines':'player props';
  return `<div class="note"><b>${have} of ${g.length} upcoming games have ${what}.</b>${none?` ${none} not pulled yet.`:''}${empty?` ${empty} were pulled but the books hadn't posted them yet (they usually post 1–3 days before kickoff).`:''}<br>To pull them, run in Terminal (free check first, then the real pull asks you to type YES):<br><code>${CMD} --dry-run${kind==='q1'?' --only q1':''}</code><br><code>${CMD}${kind==='q1'?' --only q1':''}</code></div>`;
 }

 let q1loaded=false;
 async function loadQ1(){
  const st=document.getElementById('q1status');if(!st)return;st.textContent='Loading 1st-quarter lines and team 1Q scoring…';
  try{const r=await fetch('/api/first-quarter?'+q(),{cache:'no-store'}),res=await r.json(),d=res.data||{};if(!res.ok)throw Error(res.message);
   if(d.status!=='CACHED'||!(d.games||[]).length){st.innerHTML='<b>No 1st-quarter lines for upcoming games yet.</b>'+(cover(d.coverage,'q1')||`<br><code>${CMD} --only q1</code>`);document.getElementById('q1games').innerHTML='';document.getElementById('q1rows').innerHTML='';return}
   st.innerHTML=`1Q lines pulled <b>${age(d.odds_fetched_at)} ago</b> · ${(d.games||[]).length} games${d.note?' · '+esc(d.note):''}`+cover(d.coverage,'q1');
   document.getElementById('q1games').innerHTML=(d.games||[]).map(g=>`<tr><td><b>${esc(g.away)} @ ${esc(g.home)}</b><br><small>${esc(g.team_points_source)}</small></td><td>${esc(g.away)} ${g.away_q1_pts} – ${esc(g.home)} ${g.home_q1_pts}</td><td>${pct(g.p_home_lead)}</td><td>${pct(g.p_tie)}</td><td>${pct(g.p_scoreless)}</td><td>${esc(g.away)} ×${g.away_fast_start} · ${esc(g.home)} ×${g.home_fast_start}</td><td>${esc(g.away)} D ×${g.away_def_q1} · ${esc(g.home)} D ×${g.home_def_q1}</td></tr>`).join('');
   const bets=d.bets||[];
   document.getElementById('q1rows').innerHTML=bets.length?bets.map(b=>`<tr class="${b.verdict==='BET'?'':'bb-lean'}"><td>${verdict(b)}</td><td><b>${esc(b.bet)}</b><br><small>${esc(b.game)}</small></td><td><b>${ml(b.price)}</b><br><small>${esc(b.book)}</small></td><td>${ml(b.market_fair_odds)}<br><small>${pct(b.market_fair_prob)} win</small></td><td>${b.model_prob==null?'—':pct(b.model_prob)}${b.projection!=null?'<br><small>proj '+b.projection+'</small>':''}</td><td><b>${pct(b.ev)}</b></td><td>×${Number(b.multiplier).toFixed(2)}${tags(b)}</td><td>${stake(b)}</td><td><small>${b.why.map(esc).join('<br>')}</small></td></tr>`).join(''):'<tr><td colspan="9">No 1st-quarter price beats the fair line right now. PASS.</td></tr>';
   q1loaded=true;
  }catch(e){st.textContent='1st Quarter error: '+e.message}
 }

 let unloaded=false;
 async function loadUnders(){
  const st=document.getElementById('unstatus');if(!st)return;st.textContent='Loading player projections and Under prices… the first load can take a minute.';
  try{const r=await fetch('/api/player-unders?'+q(),{cache:'no-store'}),res=await r.json(),d=res.data||{};if(!res.ok)throw Error(res.message);
   if(d.status!=='CACHED'){st.innerHTML=cover(d.coverage,'props')||'<b>No game odds cached.</b> Run update_odds.py first.';return}
   const bets=d.bets||[],n=bets.filter(b=>b.verdict==='BET').length;
   st.innerHTML=`${n} Under bets · ${bets.length} Under lines checked${d.prop_note?' · '+esc(d.prop_note):''}`+cover(d.coverage,'props');
   const f=document.getElementById('unfilter').value;
   document.getElementById('unrows').innerHTML=bets.filter(b=>f==='all'||(f==='bets'&&b.verdict==='BET')||(f==='plus'&&b.ev>0)).map(b=>{const line=parseFloat((b.bet.match(/Under ([\d.]+)/)||[])[1]);
    return `<tr class="${b.verdict==='BET'?'':'bb-lean'}"><td>${verdict(b)}</td><td><b>${esc(b.bet)}</b><br><small>${esc(b.team||'')}${b.opponent?' vs '+esc(b.opponent):''}</small></td><td><b>${ml(b.price)}</b><br><small>${esc(b.book)}</small></td><td>${b.projection==null?'—':`<b>${b.projection}</b>`}${b.projection!=null&&!isNaN(line)?`<br><small class="${b.projection<line?'bb-up':'bb-down'}">${(b.projection-line>0?'+':'')+(b.projection-line).toFixed(1)} vs line</small>`:''}</td><td>${b.baseline==null?'—':b.baseline}<br><small>${b.defense_factor?'D ×'+Number(b.defense_factor).toFixed(2):''}${b.script_factor?' · script ×'+Number(b.script_factor).toFixed(2):''}</small></td><td>${ml(b.market_fair_odds)}<br><small>${pct(b.market_fair_prob)}</small></td><td>${b.model_prob==null?'—':pct(b.model_prob)}</td><td><b>${pct(b.ev)}</b></td><td>${stake(b)}</td><td><small>${[...(b.evidence||[]),...b.why.filter(w=>/script|Projection|sharp/.test(w))].map(esc).join('<br>')}</small></td></tr>`}).join('')||'<tr><td colspan="10">No Under lines cached. Pull player props first.</td></tr>';
   unloaded=true;
  }catch(e){st.textContent='Player Unders error: '+e.message}
 }
 function init(){
  document.querySelector('[data-p="firstq"]')?.addEventListener('click',()=>{if(!q1loaded)loadQ1()});
  document.getElementById('q1refresh')?.addEventListener('click',loadQ1);
  document.querySelector('[data-p="unders"]')?.addEventListener('click',()=>{if(!unloaded)loadUnders()});
  document.getElementById('unrefresh')?.addEventListener('click',loadUnders);
  document.getElementById('unfilter')?.addEventListener('change',loadUnders);
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
