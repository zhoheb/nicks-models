// V4.9 Law of Touchdowns tab. Reads /api/law-of-touchdowns (no Odds API credits).
(function(){
 const esc=x=>String(x??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const pct=x=>x==null?'—':(100*x).toFixed(1)+'%';
 const ml=x=>x==null?'—':(x>0?'+':'')+Math.round(x);
 const mult=x=>x==null?'—':`<span class="${x>1.02?'ltd-up':x<0.98?'ltd-down':''}">×${Number(x).toFixed(2)}</span>`;
 let loaded=false;
 async function load(force){
  const status=document.getElementById('ltdstatus'),cards=document.getElementById('ltdcards'),rows=document.getElementById('ltdrows');
  if(!status)return;
  status.textContent='Loading play-by-play, coverage charting and red-zone usage… the first load can take a minute.';
  try{
   const r=await fetch('/api/law-of-touchdowns'+(force?'?refresh=1':''),{cache:'no-store'});
   const res=await r.json(),d=res.data||{};
   if(!res.ok)throw Error(res.message||('HTTP '+r.status));
   status.innerHTML=`<b>${esc(d.status)}</b>${d.week?` · Week ${esc(d.week)}`:''} · ${(d.notes||[]).map(esc).join(' • ')}`;
   cards.innerHTML=(d.games||[]).map(g=>`<article class="ltd-card"><header>${esc(g.away)} @ ${esc(g.home)}</header><ul>${
     (g.leaks||[]).map(l=>`<li><b>${esc(l.defense)}</b>${esc(l.text.slice(l.defense.length))}</li>`).join('')||'<li>No top-12 red-zone leaks on either defense.</li>'
    }</ul><div class="ltd-mw">MW: ${(g.matchup_winners||[]).map(w=>esc(w.short)).join(' / ')||'—'}${
     (g.matchup_winners||[]).map(w=>`<span><b class="ltd-v ltd-${esc(w.verdict).replace(' ','-')}">${esc(w.verdict)}</b> ${esc(w.short)} (${esc(w.team)} ${esc(w.role)}): proj ${Math.round((w.proj_rec_yds||0)+(w.proj_rush_yds||0))} yds ${mult(w.matchup_boost)}, ${pct(w.law_td_prob)} TD, fair ${ml(w.fair_odds)}${w.book_odds!=null?`, ${esc(w.book)} ${ml(w.book_odds)}, EV ${pct(w.ev)}`:''}${(w.reasons||[]).length?' · '+esc(w.reasons[0]):''}${(w.news||[]).length?'<br>📰 '+esc(w.news[0]):''}</span>`).join('')
    }</div></article>`).join('')||'<p class="note">No upcoming games found.</p>';
   rows.innerHTML=(d.players||[]).filter(p=>p.starter||document.getElementById('ltdbackups')?.checked).slice(0,250).map(p=>`<tr><td><b>${esc(p.player)}</b> ${esc(p.role)}${p.starter?'':' <small>(backup)</small>'}<br><small>${esc(p.team)} vs ${esc(p.opponent)}${p.injury_status?' · <b class="ltd-down">'+esc(p.injury_status)+'</b>':''}</small></td><td>${Math.round((p.proj_rec_yds||0)+(p.proj_rush_yds||0))}<br><small>${mult(p.matchup_boost)}</small></td><td>${esc(p.rz_targets_pg)}</td><td>${esc(p.rz_carries_pg)}</td><td>${pct(p.base_td_prob)}</td><td>${mult(Math.max(p.defense_factor_rec,p.defense_factor_rush))}</td><td>${mult(p.scheme_factor_rec*p.scheme_factor_rush)}</td><td>${mult(p.environment_factor)}</td><td><b>${pct(p.law_td_prob)}</b></td><td>${ml(p.fair_odds)}</td><td>${p.book_odds!=null?ml(p.book_odds)+'<br><small>'+esc(p.book)+'</small>':'—'}</td><td>${p.ev==null?'—':pct(p.ev)}<br><small>${esc(p.verdict)}</small></td><td><small>${(p.reasons||[]).map(esc).join('<br>')||'—'}${(p.news||[]).map(n=>'<br>📰 '+esc(n)).join('')}</small></td></tr>`).join('')||'<tr><td colspan="13">No players yet.</td></tr>';
   loaded=true;
  }catch(e){status.textContent='Law of Touchdowns error: '+e.message;}
 }
 document.querySelector('[data-p="lawtd"]')?.addEventListener('click',()=>{if(!loaded)load(false)});
 document.getElementById('ltdrefresh')?.addEventListener('click',()=>load(true));
 document.getElementById('ltdbackups')?.addEventListener('change',()=>load(false));
})();
