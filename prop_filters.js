// V5.9 Defense & Skips tab: defense rankings (points + yards allowed) and players skipped for a new situation.
(function(){
 const esc=x=>String(x??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const ord=n=>n==null?'?':n+(n%100>=11&&n%100<=13?'th':({1:'st',2:'nd',3:'rd'}[n%10]||'th'));
 const tier=t=>`<b class="pf-${t}">${t==='ELITE'?'ELITE: no overs, unders ×1.25':t==='STINGY'?'STINGY: no overs, unders ×1.15':t==='SOFT'?'SOFT: overs ×1.10':'average'}</b>`;
 const LBL={passing_yards:'pass yds',passing_attempts:'pass att',passing_completions:'completions',passing_tds:'pass TDs',passing_interceptions:'INTs',passing_longest_completion:'longest',rushing_yards:'rush yds',rushing_attempts:'rush att',rushing_tds:'rush TDs',receiving_yards:'rec yds',receptions:'receptions',receiving_tds:'rec TDs',targets:'targets'};
 let loaded=false;
 async function load(){
  const st=document.getElementById('pfstatus');if(!st)return;st.textContent='Loading defenses and checking every player… the first load can take a minute.';
  try{const r=await fetch('/api/prop-filters',{cache:'no-store'}),res=await r.json(),d=res.data||{};if(!res.ok)throw Error(res.message);
   const defs=d.defenses||[];
   document.getElementById('pfdef').innerHTML=defs.map(x=>`<tr><td><b>${esc(x.team)}</b><br><small>${x.games} games</small></td><td>${x.points??'—'}<br><small>${ord(x.points_rank)} fewest</small></td><td>${x.total_yds}<br><small>${ord(x.total_yds_rank)} fewest</small></td><td>${x.pass_yds}<br><small>${ord(x.pass_yds_rank)}</small></td><td>${x.rush_yds}<br><small>${ord(x.rush_yds_rank)}</small></td><td>${tier(x.vs_pass)}</td><td>${tier(x.vs_run)}</td></tr>`).join('')||'<tr><td colspan="7">No defense data yet.</td></tr>';
   const by={};(d.skipped||[]).forEach(s=>{const k=s.player+'|'+s.reason;(by[k]=by[k]||{...s,markets:[]}).markets.push(LBL[s.market]||s.market)});
   const rows=Object.values(by).sort((a,b)=>String(a.team).localeCompare(b.team)||a.player.localeCompare(b.player));
   document.getElementById('pfskip').innerHTML=rows.map(s=>`<tr><td><b>${esc(s.player)}</b> <small>${esc(s.position)}</small></td><td>${esc(s.team)}${s.opponent?' vs '+esc(s.opponent):''}</td><td><small>${esc([...new Set(s.markets)].join(', '))}</small></td><td>${esc(s.reason)}</td></tr>`).join('')||'<tr><td colspan="4">Nobody skipped.</td></tr>';
   st.innerHTML=`${defs.length} defenses ranked · ${new Set(rows.map(r=>r.player)).size} players skipped this week. Skipped players never show up on the Betting Board or Player Unders.`;
   loaded=true;
  }catch(e){st.textContent='Defense & Skips error: '+e.message}
 }
 function init(){
  document.querySelector('[data-p="defskips"]')?.addEventListener('click',()=>{if(!loaded)load()});
  document.getElementById('pfrefresh')?.addEventListener('click',load);
  const css=document.createElement('style');css.textContent='.pf-ELITE{color:#b42318}.pf-STINGY{color:#c4320a}.pf-SOFT{color:#067647}.pf-AVERAGE{color:inherit;font-weight:400}';document.head.appendChild(css);
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
