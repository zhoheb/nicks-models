// V6.2 Parlay tab: the safest bets to put in a parlay. Reads /api/parlay-legs (cached odds only, no Odds API credits).
(function(){
 const esc=x=>String(x??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const pct=x=>x==null?'—':(100*x).toFixed(1)+'%';
 const ml=x=>x==null?'—':(x>0?'+':'')+Math.round(x);
 const dec=o=>o>0?1+o/100:1+100/-o;
 const amer=d=>d<=1?null:d>=2?Math.round((d-1)*100):Math.round(-100/(d-1));
 const kick=t=>{try{return new Date(t).toLocaleString('en-US',{timeZone:'America/New_York',weekday:'short',hour:'numeric',minute:'2-digit'})+' ET'}catch(e){return ''}};
 const age=t=>{if(!t)return '?';const m=Math.round((Date.now()-Date.parse(t))/60000);return m<90?m+' min':m<2880?Math.round(m/60)+' h':Math.round(m/1440)+' days'};
 const css=`.pl-cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(270px,1fr));gap:10px;margin:10px 0}
 .pl-card{background:#0d1625;border:1px solid #202c41;border-radius:10px;padding:12px;display:flex;flex-direction:column;gap:6px}
 .pl-card h3{margin:0;font-size:13px;display:flex;justify-content:space-between;gap:8px}.pl-card ol{margin:0;padding-left:18px;font-size:12px;color:#c3cede}
 .pl-big{font-size:22px;font-weight:900}.pl-kind{font-size:9px;padding:2px 6px;border-radius:4px;background:#1f6b3a;color:#fff}.pl-kind.bp{background:#203450;color:#9cc7ff}
 .pl-s{display:inline-block;min-width:26px;text-align:center;padding:3px 6px;border-radius:6px;font-weight:900}.pl-sA{background:#1f8a4a;color:#fff}.pl-sB{background:#3f7d2a;color:#fff}.pl-sC{background:#6b6a1f;color:#fff}
 .pl-GOOD{color:#58da8c}.pl-FAIR{color:#c3cede}.pl-PRICEY{color:#ffb86b}
 #plbuild{position:sticky;bottom:0;background:#0b1320;border:1px solid #2b3c58;border-radius:10px;padding:10px 14px;margin-top:10px}
 #plrows input{transform:scale(1.2)}`;
 const st=document.createElement('style');st.textContent=css;document.head.appendChild(st);

 function q(){let s={};try{s=JSON.parse(localStorage.getItem('bb_settings_v1')||'{}')}catch(e){}
  const p={min_win:document.getElementById('plmin')?.value||.62};if(s.books?.length)p.books=s.books.join(',');return new URLSearchParams(p)}
 let LEGS=[],loaded=false;
 const picked=new Set();

 function card(p){
  const other=Object.entries(p.other_books||{}).map(([b,v])=>`${esc(b)} ${ml(v)}`).join(' · ');
  return `<div class="pl-card"><h3><span>${p.size}-leg parlay</span><span class="pl-kind ${p.kind==='SAFEST'?'':'bp'}">${esc(p.kind)}</span></h3>
  <div><span class="pl-big">${ml(p.price)}</span> <small>at ${esc(p.book)}</small></div>
  <div><b>${pct(p.hit_prob)}</b> to hit <small>(fair price ${ml(p.fair_price)} · EV <span class="${p.ev>=0?'bb-up':'bb-down'}">${pct(p.ev)}</span>)</small></div>
  <ol>${p.bets.map((b,i)=>`<li><b>${esc(b)}</b><br><small>${esc(p.games[i])}</small></li>`).join('')}</ol>
  ${other?`<small class="note">Other books: ${other}</small>`:''}</div>`;
 }

 function renderBuild(){
  const box=document.getElementById('plbuild');const legs=LEGS.filter(l=>picked.has(l.key));
  if(!legs.length){box.innerHTML='<small class="note">Tick legs in the table to build your own parlay.</small>';return}
  let hit=1;legs.forEach(l=>hit*=l.win_prob);
  const books=Object.keys(legs[0].prices).filter(b=>legs.every(l=>l.prices[b]!=null));
  const prices=books.map(b=>[b,legs.reduce((d,l)=>d*dec(l.prices[b]),1)]).sort((a,b)=>b[1]-a[1]);
  const games={};legs.forEach(l=>games[l.game]=(games[l.game]||0)+1);
  const same=Object.entries(games).filter(([g,n])=>n>1).map(([g])=>g);
  box.innerHTML=`<b>Your ${legs.length}-leg parlay:</b> ${pct(hit)} to hit (fair ${ml(amer(1/hit))})`+
   (prices.length?` · best price <b>${ml(amer(prices[0][1]))}</b> at ${esc(prices[0][0])} · EV <span class="${hit*prices[0][1]-1>=0?'bb-up':'bb-down'}">${pct(hit*prices[0][1]-1)}</span>`+
    (prices.length>1?`<br><small>${prices.slice(1).map(([b,d])=>esc(b)+' '+ml(amer(d))).join(' · ')}</small>`:''):' · <span class="bb-warn">no single book has all of these legs</span>')+
   (same.length?`<br><span class="bb-warn">Same game twice (${same.map(esc).join(', ')}): those legs move together, so the real chance is different from the number shown, and books may not allow it outside a same-game parlay.</span>`:'')+
   ` <button id="plclear">Clear</button>`;
  document.getElementById('plclear').onclick=()=>{picked.clear();renderRows();renderBuild()};
 }

 function renderRows(){
  const f=document.getElementById('plfilter').value;
  const rows=LEGS.filter(l=>f==='all'||(f==='games'&&!l.is_prop)||(f==='props'&&l.is_prop)||(f==='fair'&&l.price_tag!=='PRICEY'));
  document.getElementById('plrows').innerHTML=rows.length?rows.map(l=>`<tr><td><input type="checkbox" data-k="${esc(l.key)}" ${picked.has(l.key)?'checked':''}></td>
   <td><span class="pl-s pl-s${l.safety}" title="A = 75%+ to win, B = 68-75%, C = under 68%">${l.safety}</span></td>
   <td><b>${esc(l.bet)}</b><br><small>${esc(l.game)} · ${kick(l.commence_time)}</small></td>
   <td><b>${pct(l.win_prob)}</b><br><small>fair ${ml(l.fair_odds)}</small></td>
   <td><b>${ml(l.price)}</b><br><small>${esc(l.best_book)}</small></td>
   <td class="pl-${l.price_tag}"><b>${esc(l.price_tag)}</b><br><small>EV ${pct(l.ev)}</small></td>
   <td>${l.model_prob==null?'—':pct(l.model_prob)}${l.model_agrees==null?'':l.model_agrees?'<br><small class="bb-up">agrees</small>':'<br><small class="bb-warn">less sure</small>'}</td>
   <td><small>${Object.entries(l.prices).map(([b,v])=>esc(b)+' '+ml(v)).join('<br>')}</small></td>
   <td><small>${l.why.map(esc).join('<br>')}</small></td></tr>`).join(''):'<tr><td colspan="9">No legs clear the win-chance bar. Lower "Min win chance" above.</td></tr>';
  document.querySelectorAll('#plrows input[type=checkbox]').forEach(x=>x.onchange=()=>{x.checked?picked.add(x.dataset.k):picked.delete(x.dataset.k);renderBuild()});
 }

 async function load(){
  const s=document.getElementById('plstatus');s.textContent='Loading parlay legs from cached odds… the first load can take a minute.';
  try{const r=await fetch('/api/parlay-legs?'+q(),{cache:'no-store'}),res=await r.json(),d=res.data||{};if(!res.ok)throw Error(res.message);
   if(d.status!=='CACHED'){s.innerHTML='<b>No game odds cached.</b> Run update_odds.py first.';return}
   LEGS=d.legs||[];
   s.innerHTML=`${LEGS.length} safe legs in ${d.games} games · odds pulled <b>${age(d.odds_fetched_at)} ago</b> · parlay books: ${esc((d.books||[]).join(', '))}`+
    (d.prop_note?`<br><small>${esc(d.prop_note)}</small>`:'')+`<br><small>${(d.rules||[]).map(esc).join(' ')}</small>`;
   document.getElementById('plcards').innerHTML=(d.parlays||[]).map(card).join('')||'<div class="note">Not enough games with safe legs to suggest a parlay.</div>';
   renderRows();renderBuild();loaded=true;
  }catch(e){s.textContent='Parlay tab error: '+e.message}
 }
 function init(){
  document.querySelector('[data-p="parlay"]')?.addEventListener('click',()=>{if(!loaded)load()});
  document.getElementById('plrefresh')?.addEventListener('click',load);
  document.getElementById('plmin')?.addEventListener('change',load);
  document.getElementById('plfilter')?.addEventListener('change',renderRows);
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
