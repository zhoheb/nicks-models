// V5.2 Matchups tab: team vs team (pass + run), receivers, running backs. Reads /api/receiver-matchups (no Odds API credits).
(function(){
 const esc=x=>String(x??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const pct=x=>x==null?'—':(100*x).toFixed(0)+'%';
 const n2=x=>x==null?'—':Number(x).toFixed(2);
 const tag=l=>l?`<span class="${l==='Weak'?'ltd-up':l==='Tough'?'ltd-down':''}">${esc(l)}</span>`:'—';
 const vcls={SMASH:'ltd-BET',GOOD:'ltd-LEAN',NEUTRAL:'',AVOID:'ltd-NO-VALUE'};
 let data=null,filter='all';
 function render(){
  if(!data)return;
  const rows=(data.rows||[]).filter(r=>filter==='all'||(r.position===filter&&filter!=='RB')||(filter==='RB'&&r.position==='RB')||(filter==='good'&&(r.verdict==='SMASH'||r.verdict==='GOOD')));
  document.getElementById('rmrows').innerHTML=rows.map(r=>{const c=r.coverage||{},d=r.defense_vs_position||{};
   return `<tr><td><b class="ltd-v ${vcls[r.verdict]||''}">${esc(r.verdict)}</b></td><td><b>${esc(r.player)}</b> ${esc(r.role)}<br><small>${esc(r.team)}${r.injury_status?' · <b class="ltd-down">'+esc(r.injury_status)+'</b>':''}</small></td><td>${esc(r.opponent)}</td>
   <td>${r.coverage?pct(c.target_share_vs_man)+' / '+pct(c.target_share_vs_zone):'—'}</td><td>${r.coverage?n2(c.yds_per_dropback_vs_man)+' / '+n2(c.yds_per_dropback_vs_zone):'—'}</td><td>${r.coverage?esc(c.tds_vs_man)+' / '+esc(c.tds_vs_zone):'—'}</td>
   <td><b>${r.coverage?esc(c.better_vs==='both'?'even':c.better_vs.toUpperCase()):'—'}</b>${c.blitz_note?'<br><small>'+esc(c.blitz_note)+'</small>':''}</td>
   <td>${r.coverage?pct(c.opp_man_rate)+' man / '+pct(c.opp_zone_rate)+' zone<br><small>blitz '+pct(c.opp_blitz_rate)+(c.opp_top_shells||[]).map(s=>' · '+esc(s.shell)+' '+pct(s.rate)).join('')+'</small>':'<small>no charting</small>'}</td>
   <td>${r.scheme_fit==null?'—':`<span class="${r.scheme_fit>=1.05?'ltd-up':r.scheme_fit<=.95?'ltd-down':''}">×${n2(r.scheme_fit)}</span>`}</td>
   <td>${tag(d.label)}<br><small>${d.yards_rank?'yds '+esc(d.yards_rank)+' · TDs '+esc(d.td_rank)+' · RZ '+esc(d.rz_targets_rank):''}</small></td>
   <td>${r.proj_rec_yds==null?'—':Math.round(r.proj_rec_yds)}</td><td><small>${(r.why||[]).map(esc).join('<br>')}${(r.news||[]).map(x=>'<br>📰 '+esc(x)).join('')}</small></td></tr>`}).join('')||'<tr><td colspan="12">No receivers match.</td></tr>';
  const sc=x=>`<b class="${x>=60?'ltd-up':x<40?'ltd-down':''}">${x}</b>`;
  document.getElementById('rmgames').innerHTML=(data.games||[]).map(g=>`<article class="ltd-card mu-card"><header>${esc(g.label)}</header>${(g.sides||[]).map(sd=>{const s=sd.script,rd=sd.run_defense||{},pd=sd.pass_defense||{};
    return `<div class="mu-side"><div class="mu-head"><b>${esc(sd.offense)} offense vs ${esc(sd.defense)} D</b><span class="mu-lean">${esc(sd.lean)}</span></div>
    <div class="mu-scores"><span>Pass matchup ${sc(sd.pass_score)}</span><span>Run matchup ${sc(sd.run_score)}</span>${s?`<span>${esc(s.label)}</span>`:''}</div>
    <small>${esc(sd.defense)} vs WR ${tag(pd.WR?.label)} · TE ${tag(pd.TE?.label)} · RB catches ${tag(pd.RB?.label)} · RB runs ${tag(rd.label)}${rd.ypc?` (${esc(rd.rush_yds_pg)} yds/g, ${esc(rd.ypc)} ypc)`:''}</small>
    <ul>${(sd.receivers||[]).map(r=>`<li><b class="ltd-v ${vcls[r.verdict]||''}">${esc(r.verdict)}</b> ${esc(r.player)} ${esc(r.position)} · ${r.proj_rec_yds==null?'—':Math.round(r.proj_rec_yds)} rec yds${r.scheme_fit?' · fit ×'+n2(r.scheme_fit):''}</li>`).join('')}${(sd.rushers||[]).map(r=>`<li><b class="ltd-v ${vcls[r.verdict]||''}">${esc(r.verdict)}</b> ${esc(r.player)} RB · ${Math.round(r.proj_rush_yds||0)} rush yds + ${Math.round(r.proj_rec_yds||0)} rec yds</li>`).join('')}</ul></div>`}).join('')}</article>`).join('')||'<p class="note">No games on the slate yet.</p>';
  const rf=filter==='good'?(r=>r.verdict==='SMASH'||r.verdict==='GOOD'):(r=>filter==='all'||filter==='RB');
  document.getElementById('rmrush').innerHTML=(data.rushers||[]).filter(rf).map(r=>{const d=r.run_defense||{};
   return `<tr><td><b class="ltd-v ${vcls[r.verdict]||''}">${esc(r.verdict)}</b></td><td><b>${esc(r.player)}</b> ${esc(r.role)}<br><small>${esc(r.team)}${r.injury_status?' · <b class="ltd-down">'+esc(r.injury_status)+'</b>':''}</small></td><td>${esc(r.opponent)}</td><td>${esc(r.carries_pg)}</td><td>${tag(d.label)}<br><small>${d.yards_rank?'yds rank '+esc(d.yards_rank)+' · ypc rank '+esc(d.ypc_rank):''}</small></td><td>${d.ypc??'—'}<br><small>league ${d.league_ypc??'—'}</small></td><td><span class="${r.run_volume>=1.03?'ltd-up':r.run_volume<=.97?'ltd-down':''}">×${n2(r.run_volume)}</span></td><td><b>${Math.round(r.proj_rush_yds||0)}</b></td><td>${Math.round(r.proj_rec_yds||0)}</td><td><small>${(r.why||[]).map(esc).join('<br>')}</small></td></tr>`}).join('')||'<tr><td colspan="10">No running backs match.</td></tr>';
  document.getElementById('rmdefs').innerHTML=(data.defenses||[]).map(d=>{const p=d.profile||{};
   return `<tr><td><b>${esc(d.team)}</b></td><td><small>vs ${esc(d.opponent)}</small></td>${['WR','TE','RB'].map(k=>`<td>${tag(p[k]?.label)}<br><small>${p[k]?'avg rank '+esc(p[k].avg_rank):''}</small></td>`).join('')}<td>${tag(d.run?.label)}<br><small>${d.run?.ypc?esc(d.run.rush_yds_pg)+' yds/g · '+esc(d.run.ypc)+' ypc':''}</small></td><td>${pct(d.man_rate)}</td><td>${pct(d.blitz_rate)}</td><td><small>${(d.top_shells||[]).map(s=>esc(s.shell)+' '+pct(s.rate)).join(' · ')||'—'}</small></td></tr>`}).join('');
 }
 async function load(force){
  const st=document.getElementById('rmstatus'); if(!st)return;
  st.textContent='Loading play-by-play and coverage charting… the first load can take a minute.';
  try{const r=await fetch('/api/receiver-matchups'+(force?'?refresh=1':''),{cache:'no-store'}),res=await r.json();
   if(!res.ok)throw Error(res.message||('HTTP '+r.status)); data=res.data||{};
   st.innerHTML=`<b>${esc(data.status)}</b>${data.week?' · Week '+esc(data.week):''} · Coverage: ${esc(data.coverage_source||'not available')} · ${(data.notes||[]).filter(n=>/overage|njur|charting/.test(n)).map(esc).join(' • ')}`;
   render();
  }catch(e){st.textContent='Matchups error: '+e.message;}
 }
 document.querySelector('[data-p="matchupfit"]')?.addEventListener('click',()=>{if(!data)load(false)});
 document.getElementById('rmrefresh')?.addEventListener('click',()=>load(true));
 document.querySelectorAll('.rmf').forEach(b=>b.addEventListener('click',()=>{document.querySelectorAll('.rmf').forEach(x=>x.classList.remove('active'));b.classList.add('active');filter=b.dataset.f;render();}));
})();
