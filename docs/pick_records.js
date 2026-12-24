// V5.4 Receipts tab: Betting Board pick records by grade. Reads /api/board-picks (no Odds API credits).
(function(){
 const esc=x=>String(x??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const pct=x=>x==null?'—':(100*x).toFixed(1)+'%';
 const ml=x=>x==null?'—':(x>0?'+':'')+Math.round(x);
 const u=x=>x==null?'—':`<span class="${x>0?'bb-up':x<0?'bb-down':''}">${x>0?'+':''}${Number(x).toFixed(2)}u</span>`;
 const grade=g=>`<span class="bb-grade bb-g${g}">${g}<small>/5</small></span>`;
 const res={W:'bb-up',L:'bb-down'};
 let data=null,filter='all';
 function render(){
  if(!data)return;
  const o=data.overall||{};
  document.getElementById('rcgrades').innerHTML=(data.by_grade||[]).map(g=>`<article class="rc-card"><div>${grade(g.grade)}</div><b>${esc(g.record)}</b><span>${g.win_rate==null?'no results yet':pct(g.win_rate)+' wins'}</span><span>${u(g.flat_units)} flat · ${u(g.kelly_units)} Kelly</span><small>${g.picks} picks${g.open?' · '+g.open+' open':''}</small></article>`).join('')+`<article class="rc-card rc-all"><div><b>ALL</b></div><b>${esc(o.record)}</b><span>${o.win_rate==null?'no results yet':pct(o.win_rate)+' wins'}</span><span>${u(o.flat_units)} flat · ${u(o.kelly_units)} Kelly</span><small>${o.picks||0} picks · CLV ${pct(o.avg_clv)}</small></article>`;
  document.getElementById('rcgraderows').innerHTML=(data.by_grade||[]).map(g=>`<tr><td>${grade(g.grade)}</td><td>${g.picks}</td><td><b>${esc(g.record)}</b></td><td>${pct(g.win_rate)}</td><td>${u(g.flat_units)}</td><td>${pct(g.flat_roi)}</td><td>${u(g.kelly_units)}</td><td>${pct(g.kelly_roi)}</td><td>${pct(g.avg_clv)}</td><td>${pct(g.beat_close)}</td><td>${g.open}</td></tr>`).join('');
  document.getElementById('rctyperows').innerHTML=(data.by_type||[]).map(g=>`<tr><td><b>${esc(g.type)}</b></td><td>${g.picks}</td><td><b>${esc(g.record)}</b></td><td>${pct(g.win_rate)}</td><td>${u(g.flat_units)}</td><td>${pct(g.flat_roi)}</td><td>${u(g.kelly_units)}</td><td>${pct(g.avg_clv)}</td><td>${g.open}</td></tr>`).join('');
  const rows=(data.picks||[]).filter(p=>filter==='all'||(filter==='open'?p.status==='OPEN':String(p.grade)===filter));
  document.getElementById('rcrows').innerHTML=rows.map(p=>`<tr><td>${grade(p.grade)}</td><td><small>${esc(new Date(p.commence_time).toLocaleString([], {weekday:'short',month:'numeric',day:'numeric',hour:'numeric',minute:'2-digit'}))}</small></td><td><b>${esc(p.bet)}</b><br><small>${esc(p.game)}</small></td><td><b>${ml(p.price)}</b><br><small>${esc(p.book)}</small></td><td>${pct(p.fair_prob)}</td><td>${pct(p.ev)}</td><td>${Number(p.units||0).toFixed(1)}u</td><td>${pct(p.close_fair_prob)}</td><td>${p.clv==null?'—':`<span class="${p.clv>0?'bb-up':'bb-down'}">${p.clv>0?'+':''}${(100*p.clv).toFixed(1)}%</span>`}</td><td><b class="${res[p.result]||''}">${esc(p.result||'OPEN')}</b>${p.actual!=null?`<br><small>actual ${p.actual}</small>`:''}${p.grade_note?`<br><small>${esc(p.grade_note)}</small>`:''}</td><td>${p.status==='GRADED'?u(p.profit_units):'—'}</td><td><select data-id="${p.id}" class="rcfix"><option value="">—</option><option>W</option><option>L</option><option>P</option><option>VOID</option><option value="OPEN">reopen</option></select></td></tr>`).join('')||'<tr><td colspan="12">No picks yet. Open the Betting Board after pulling odds and every BET is saved here automatically.</td></tr>';
  document.querySelectorAll('.rcfix').forEach(x=>x.onchange=async()=>{if(!x.value)return;
   const r=await fetch(`/api/board-picks/${x.dataset.id}/grade`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({result:x.value})});
   const j=await r.json();if(j.ok){data={...data,...j.data};render()}});
 }
 async function load(){
  const st=document.getElementById('rcstatus');if(!st)return;st.textContent='Grading finished games and loading records…';
  try{const r=await fetch('/api/board-picks',{cache:'no-store'}),j=await r.json();if(!j.ok)throw Error(j.message);data=j.data;
   const o=data.overall||{};st.innerHTML=`<b>${o.picks||0}</b> Betting Board picks saved · ${o.graded||0} graded · ${o.open||0} open${(data.notes||[]).length?' · '+data.notes.map(esc).join(' • '):''}`;render();
  }catch(e){st.textContent='Receipts error: '+e.message}
 }
 function init(){
  document.querySelector('[data-p="receipts"]')?.addEventListener('click',load);
  document.getElementById('rcrefresh')?.addEventListener('click',load);
  document.querySelectorAll('.rcf').forEach(b=>b.addEventListener('click',()=>{document.querySelectorAll('.rcf').forEach(x=>x.classList.remove('active'));b.classList.add('active');filter=b.dataset.g;render()}));
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
