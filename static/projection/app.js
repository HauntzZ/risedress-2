(function(){
const $=i=>document.getElementById(i),C=window.Core;
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const nf=n=>n==null?'–':Math.round(n).toLocaleString('en-US'),pc=n=>(n*100).toFixed(2)+'%',f2=n=>n==null?'–':n.toFixed(2);
const MN=['January','February','March','April','May','June','July','August','September','October','November','December'];
const mName=m=>MN[+m.slice(5,7)-1]+' '+m.slice(0,4),dd=d=>d?`${d.slice(8)} ${MN[+d.slice(5,7)-1].slice(0,3)}${d.slice(0,4)!==S.month.slice(0,4)?' '+d.slice(2,4):''}`:'–';
const tag=(t,c)=>`<span class="tag ${esc(c||t)}">${esc(t)}</span>`;
const today=new Date().toLocaleDateString('en-CA');
const TABS=[['overview','Overview'],['startup','Start-up'],['smv','SMV risk'],['lines','Lines'],['process','Special process'],['delivery','Delivery'],['plan','IE action plan'],['data','Data & upload']];
const S={plans:[window.BASELINE],month:'2027-01',ver:null,line:'',buyer:'',status:'',tab:'overview',day:null,sort:{},actions:{},db:null,dbState:'connecting',dl:null,up:null,q:''};
let A,E;

/* ---------- storage: every commit is a new plan document; nothing is overwritten ---------- */
async function init(){
 route();render();
 try{const use=window.claude&&window.claude.use;if(!use){S.dbState='none';return render()}
  S.dl=await window.claude.use('downloads');S.db=await window.claude.use('db');
  if(!S.db){S.dbState='none';return render()}
  S.db.collection('plans').onSnapshot(q=>{const P=q.docs.map(d=>({...d.data(),id:d.id}));S.plans=[window.BASELINE,...P];S.dbState='ok';render()},()=>{S.dbState='error';render()});
  S.db.collection('actions').onSnapshot(q=>{S.actions={};q.docs.forEach(d=>S.actions[d.id]=d.data().status);if(S.tab==='plan')render()},()=>{});
 }catch(e){S.dbState='error';render()}
}
const versions=m=>S.plans.filter(p=>p.month===m).sort((a,b)=>a.version-b.version||String(a.uploadedAt).localeCompare(String(b.uploadedAt)));
const rowsOf=p=>p.rows||(p.rowsJson?JSON.parse(p.rowsJson):[]);
const plan=()=>{const v=versions(S.month);return v.find(p=>p.id===S.ver)||v[v.length-1]};

/* ---------- shared pieces ---------- */
const panel=(title,sub,body,cls='')=>`<section class="p ${cls}"><h2>${title}</h2>${sub?`<p class="sub">${sub}</p>`:''}${body}</section>`;
const bars=(items,fmt=nf)=>{if(!items.length)return '<div class="empty">No data for this filter.</div>';const m=Math.max(...items.map(x=>x[1]),1);return items.map(([l,v,x])=>`<div class="bar"><span>${esc(l)}</span><span><i style="width:${v/m*100}%"></i></span><em>${fmt(v)}${x?' · '+esc(x):''}</em></div>`).join('')};
function table(id,cols,rows){ /* cols: [label, value fn, html fn, numeric] */
 if(!rows.length)return '<div class="empty">No rows match the current filters.</div>';
 const s=S.sort[id];if(s)rows=[...rows].sort((a,b)=>{const x=cols[s[0]][1](a),y=cols[s[0]][1](b);return(typeof x==='number'&&typeof y==='number'?x-y:String(x??'').localeCompare(String(y??''),undefined,{numeric:true}))*s[1]});
 return `<div class="tw"><table><thead><tr>${cols.map((c,i)=>`<th class="${c[3]?'n':''}" data-t="${id}" data-c="${i}" tabindex="0">${c[0]}${s&&s[0]===i?(s[1]>0?' ▲':' ▼'):''}</th>`).join('')}</tr></thead><tbody>${rows.map(r=>`<tr>${cols.map(c=>`<td class="${c[3]?'n':c[4]?'w':''}">${c[2]?c[2](r):esc(c[1](r))}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`}
const K={style:['Style',e=>e.code,e=>`<b>${esc(e.code)}</b><br><span class="note">${esc(e.desc.split('\n').slice(1).join(' · ').slice(0,60))}</span>`],
 line:['Line',e=>e.group,e=>esc(e.lines.join(' + '))],buyer:['Buyer',e=>e.buyer],smv:['SMV Sew',e=>e.smv,e=>f2(e.smv),1],qty:['Qty plan',e=>e.qty,e=>nf(e.qty),1],
 bulk:['PSD Bulk',e=>e.bulk,e=>dd(e.bulk)],prep:['PSD Prep',e=>e.prep||'',e=>e.prep?dd(e.prep):'<span class="note">Not provided</span>'],psfd:['PSFD',e=>e.psfd,e=>dd(e.psfd)],dely:['DELY',e=>e.dely,e=>dd(e.dely)],
 st:['Delivery',e=>e.status||'',e=>e.status?tag(e.status,e.status==='TIGHT'?'TIGHT':'OK'):'–'],cls:['SMV class',e=>e.smv??-1,e=>tag(e.cls,e.cls==='Very High'?'High':e.cls==='High'?'Medium':'Normal')],
 tier:['Priority',e=>e.score,e=>tag(e.tier)+` <span class="note">${e.score}</span>`,0],proc:['Special process',e=>e.proc||'',e=>esc(e.proc||'–')],why:['Why it may struggle',e=>e.why,null,0,1]};
const cols=s=>s.split(' ').map(k=>K[k]);
const uniq=a=>new Set(a).size,sum=(a,f)=>a.reduce((s,x)=>s+(f(x)||0),0),hi=e=>e.cls==='High'||e.cls==='Very High';
const by=(list,keyf)=>{const m=new Map();list.forEach(e=>[].concat(keyf(e)).forEach(k=>(m.get(k)||m.set(k,[]).get(k)).push(e)));return[...m]};
const comp=(list,keyf)=>bars(by(list,keyf).map(([k,L])=>[k,sum(L,e=>e.qty),uniq(L.map(e=>e.code))+' style(s)']).sort((a,b)=>b[1]-a[1]));

/* ---------- charts ---------- */
function trend(daily){const W=900,H=270,L=34,R=52,T=14,B=30,n=daily.length,bw=(W-L-R)/n,ms=Math.max(...daily.map(d=>d.styles),1),mq=Math.max(...daily.map(d=>d.qty),1),y=v=>T+(H-T-B)*(1-v);
 let s=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Start-up by date">`;
 for(let i=0;i<=4;i++){const v=i/4;s+=`<line x1="${L}" x2="${W-R}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/><text x="${L-6}" y="${y(v)+4}" text-anchor="end">${+(ms*v).toFixed(1)}</text><text x="${W-R+6}" y="${y(v)+4}">${v*100}%</text>`}
 daily.forEach((d,i)=>{const x=L+i*bw;s+=`<g data-day="${d.d}" style="cursor:pointer"><title>${dd(d.d)}: ${d.styles} new style(s), ${nf(d.qty)} pcs; daily ${pc(d.ps)} styles / ${pc(d.pq)} qty; cumulative ${pc(d.cps)} / ${pc(d.cpq)}</title><rect x="${x}" y="${T}" width="${bw}" height="${H-T-B}" fill="transparent"/><rect x="${x+2}" width="${bw*.42}" y="${y(d.styles/ms)}" height="${y(0)-y(d.styles/ms)}" fill="var(--blue)"/><rect x="${x+2+bw*.44}" width="${bw*.34}" y="${y(d.qty/mq)}" height="${y(0)-y(d.qty/mq)}" fill="var(--teal)" opacity=".75"/><text x="${x+bw/2}" y="${H-12}" text-anchor="middle">${d.day}</text></g>`});
 for(const[k,c,da]of[['cps','var(--blue)',''],['cpq','var(--teal)','5 4']])s+=`<polyline fill="none" stroke="${c}" stroke-width="2" stroke-dasharray="${da}" points="${daily.map((d,i)=>`${L+i*bw+bw/2},${y(d[k])}`).join(' ')}"/>`;
 return s+`</svg><p class="note">Blue bar: new unique styles (left axis). Teal bar: planned pcs, scaled to the peak day (${nf(mq)} pcs). Solid line: cumulative % of styles. Dashed line: cumulative % of quantity (right axis). Select a day to open it.</p>`}
function scatter(L){const W=900,H=360,l=56,r=20,t=14,b=38,p=L.filter(e=>e.smv!=null);if(!p.length)return '<div class="empty">No SMV data.</div>';
 const mx=Math.ceil(Math.max(...p.map(e=>e.smv))/10)*10,my=Math.ceil(Math.max(...p.map(e=>e.qty))/5000)*5000,ms=Math.max(...p.map(e=>e.sam)),X=v=>l+(W-l-r)*v/mx,Y=v=>t+(H-t-b)*(1-v/my),col={Critical:'var(--red)',High:'var(--amber)',Medium:'var(--blue)',Normal:'var(--teal)'};
 let s=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="SMV Sew against planned quantity">`;
 for(let i=0;i<=5;i++){s+=`<line x1="${l}" x2="${W-r}" y1="${Y(my*i/5)}" y2="${Y(my*i/5)}" stroke="var(--line)"/><text x="${l-6}" y="${Y(my*i/5)+4}" text-anchor="end">${nf(my*i/5)}</text>`}
 for(let v=0;v<=mx;v+=10)s+=`<text x="${X(v)}" y="${H-22}" text-anchor="middle">${v}</text>`;
 for(const[v,n]of[[A.th.p75,'P75'],[A.th.p90,'P90']])s+=`<line x1="${X(v)}" x2="${X(v)}" y1="${t}" y2="${H-b}" stroke="var(--mute)" stroke-dasharray="4 4"/><text x="${X(v)+4}" y="${t+10}">${n} ${f2(v)}</text>`;
 [...p].sort((a,b)=>b.sam-a.sam).forEach(e=>{s+=`<circle cx="${X(e.smv)}" cy="${Y(e.qty)}" r="${4+14*Math.sqrt(e.sam/ms)}" fill="${col[e.tier]}" fill-opacity=".55" stroke="${col[e.tier]}"><title>${esc(e.code)} · line ${esc(e.group)} · SMV ${f2(e.smv)} · ${nf(e.qty)} pcs · ${nf(e.sam)} std. minutes · ${e.tier}</title></circle>`});
 p.filter(e=>e.tier==='Critical').sort((a,b)=>a.smv-b.smv).forEach((e,i)=>s+=`<text x="${X(e.smv)}" y="${Y(e.qty)-16-(i%3)*14}" text-anchor="middle" style="fill:var(--ink)">${esc(e.code)}</text>`);
 return s+`<text x="${W/2}" y="${H-4}" text-anchor="middle">SMV Sew (minutes)</text></svg><p class="note">Bubble size: sewing standard minutes (SMV Sew × planned qty). Colour: <b style="color:var(--red)">Critical</b>, <b style="color:var(--amber)">High</b>, <b style="color:var(--blue)">Medium</b>, <b style="color:var(--teal)">Normal</b>.</p>`}
function timeline(L){if(!L.length)return '<div class="empty">No rows.</div>';const all=L.flatMap(e=>[e.bulk,e.psfd,e.dely]).filter(Boolean).sort(),a=all[0],n=Math.max(C.days(a,all[all.length-1]),1),W=900,l=190,rh=17,H=L.length*rh+30,X=d=>l+(W-l-14)*C.days(a,d)/n;
 let s=`<div class="tw" style="max-height:560px"><svg viewBox="0 0 ${W} ${H}" style="min-width:640px" role="img" aria-label="Style timeline">`;
 for(let i=0;i<=n;i+=7){const d=C.addD(a,i);s+=`<line x1="${X(d)}" x2="${X(d)}" y1="16" y2="${H}" stroke="var(--line)"/><text x="${X(d)}" y="11" text-anchor="middle">${dd(d)}</text>`}
 L.forEach((e,i)=>{const y=22+i*rh,c=e.status==='TIGHT'?'var(--red)':'var(--blue)';s+=`<g><title>${esc(e.code)}: PSD Bulk ${dd(e.bulk)}, PSFD ${dd(e.psfd)}, DELY ${dd(e.dely)}, ${esc(e.status||'no status')}</title><text x="0" y="${y+9}">${esc(e.group+' · '+e.code)}</text>`+(e.psfd?`<rect x="${X(e.bulk)}" y="${y+2}" width="${Math.max(2,X(e.psfd)-X(e.bulk))}" height="8" fill="${c}" opacity=".8"/>`:'')+(e.dely?`<path d="M${X(e.dely)} ${y} l5 6 l-5 6 l-5 -6z" fill="var(--panel)" stroke="${c}" stroke-width="1.6"/>`:'')+'</g>'});
 return s+'</svg></div><p class="note">Bar: PSD Bulk to PSFD. Diamond: DELY. Red: TIGHT.</p>'}

/* ---------- views ---------- */
function insights(){const d=A.daily.filter(x=>x.entries),o=[],firstDay=d[0];
 if(!E.length)return[];
 if(firstDay)o.push(`Production starts ${dd(firstDay.d)} with <b>${firstDay.styles} style(s)</b> (${pc(firstDay.ps)} of styles) and <b>${nf(firstDay.qty)} pcs</b> (${pc(firstDay.pq)} of quantity).`);
 const w=A.daily.slice(0,7),half=A.daily.find(x=>x.cps>=.5);o.push(`Days 1–7 carry ${w.reduce((s,x)=>s+x.styles,0)} of ${A.codes.length} new styles and ${pc(w[6].cpq)} of quantity.${half?` Half of all styles have started by ${dd(half.d)}.`:''}`);
 const peak=[...A.daily].sort((a,b)=>b.styles-a.styles||b.qty-a.qty)[0];o.push(`Busiest start date by style count: ${dd(peak.d)} (${peak.styles} styles, ${nf(peak.qty)} pcs).`);
 const g=by(E,e=>e.group).map(([k,L])=>[k,sum(L,e=>e.qty),sum(L,e=>e.sam),uniq(L.flatMap(e=>e.lines))]);
 if(g.length){const q=[...g].sort((a,b)=>b[1]/b[3]-a[1]/a[3])[0],m=[...g].sort((a,b)=>b[2]/b[3]-a[2]/a[3])[0];o.push(`Per physical line, line group ${esc(q[0])} has the most pieces (${nf(q[1]/q[3])}); line group ${esc(m[0])} has the most sewing standard minutes (${nf(m[2]/m[3])}).`)}
 const cr=E.filter(e=>e.tier==='Critical');o.push(cr.length?`<b>${cr.length} schedule entr${cr.length>1?'ies are':'y is'} Critical</b>: ${cr.map(e=>esc(e.code)+' (line '+esc(e.group)+', '+dd(e.bulk)+')').join(', ')}.`:'No schedule entry reaches Critical priority under the current scoring.');
 const inv=E.filter(e=>e.dely&&e.psfd&&e.dely<e.psfd);if(inv.length)o.push(`${inv.length} entr${inv.length>1?'ies have':'y has'} DELY earlier than PSFD. Confirm dates with planning.`);
 if(E.every(e=>!e.prep))o.push('PSD Prep is empty in the source, so preparation readiness cannot be tracked from this file.');
 const cq=A.carryQty;if(cq)o.push(`Lines also carry styles that started before ${mName(S.month)} (${nf(cq)} planned pcs in those rows, not included in month totals).`);
 return o}
function kpis(){const hs=uniq(E.filter(hi).map(e=>e.code)),ti=uniq(E.filter(e=>e.status==='TIGHT').map(e=>e.code)),sp=uniq(E.filter(e=>e.tags.some(t=>t!=='Non wash')).map(e=>e.code));
 const k=[[uniq(E.map(e=>e.code)),'Unique style codes'],[E.length,'Style/colour schedule entries'],[nf(sum(E,e=>e.qty)),'Planned qty (pcs, Qty per Line)'],[uniq(E.flatMap(e=>e.lines)),`Physical lines in plan (${uniq(E.map(e=>e.group))} line groups)`],[uniq(E.map(e=>e.code)),`Styles starting up in ${mName(S.month)} (${uniq(E.filter(e=>e.carried).map(e=>e.code))} also ran earlier)`],[hs,'High and Very High SMV styles','amb'],[ti,'Styles with a TIGHT entry','red'],[sp,'Styles with special process']];
 return `<div class="kpis">${k.map(x=>`<div class="k ${x[2]||''}"><b>${x[0]}</b><span>${esc(x[1])}</span></div>`).join('')}</div>`}
const top=()=>[...E].sort((a,b)=>b.score-a.score||a.bulk.localeCompare(b.bulk));
const V={
overview:()=>kpis()+panel('Executive insight','Generated from the selected plan and filters.',`<ul class="ins">${insights().map(x=>`<li>${x}</li>`).join('')}</ul>`,'s5')+panel('Start-up through the month','',trend(A.daily),'s7')
 +panel('Highest operational risk','Top 10 by priority score. Scoring rules are listed under IE action plan.',table('top',cols('tier style line smv qty bulk st why'),top().slice(0,10)))
 +panel('Workload by line group','Planned pcs, total for the group.',bars(by(E,e=>e.group).map(([k,L])=>['Line '+k,sum(L,e=>e.qty),nf(sum(L,e=>e.sam))+' std. min']).sort((a,b)=>b[1]-a[1])),'s6')+panel('Volume by buyer','',comp(E,e=>e.buyer||'No buyer'),'s6'),
startup:()=>{const act=A.daily.filter(d=>d.entries);if(!S.day||!S.day.startsWith(S.month))S.day=act[0]?.d;
 const off=(new Date(S.month+'-01T00:00:00Z').getUTCDay()+6)%7,first3=act.slice(0,3).map(d=>d.d),mx=Math.max(...A.daily.map(d=>d.qty),1);
 const cal=`<div class="cal">${['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].map(x=>`<div class="h">${x}</div>`).join('')}${'<div></div>'.repeat(off)}${A.daily.map(d=>`<button class="day ${d.d===S.day?'sel':''} ${first3.includes(d.d)?'first':''}" data-day="${d.d}" style="${d.qty?`background:color-mix(in srgb,var(--blue) ${8+28*d.qty/mx}%,var(--panel))`:''}"><b>${d.day}</b>${d.entries?`<br>${d.styles} new · ${pc(d.ps)}<br>${nf(d.qty)} pcs · ${pc(d.pq)}`:''}</button>`).join('')}</div><p class="note">“New” counts each style code once, on its first PSD Bulk date. Denominators: ${A.codes.length} styles and ${nf(A.total)} pcs in the filtered month. Teal top edge: first three start dates. PSD Bulk is the planned start, not actual start.</p>`;
 const day=S.day,D=E.filter(e=>e.bulk===day),i=A.daily.find(x=>x.d===day);
 const spot=!i?'<div class="empty">No start-up in this month.</div>':`<div class="kpis"><div class="k"><b>${uniq(D.map(e=>e.code))}</b><span>Styles with PSD Bulk that day (${i.styles} new)</span></div><div class="k"><b>${pc(i.ps)}</b><span>New styles ÷ ${A.codes.length}</span></div><div class="k"><b>${nf(i.qty)}</b><span>Planned pcs</span></div><div class="k"><b>${pc(i.pq)}</b><span>Qty ÷ ${nf(A.total)}</span></div><div class="k"><b>${esc([...new Set(D.flatMap(e=>e.lines))].join(', ')||'–')}</b><span>Physical lines</span></div></div><br>`+table('spot',cols('style line buyer proc smv qty prep bulk psfd dely st tier why'),D);
 return panel(`Spotlight: ${day?dd(day)+' '+day.slice(0,4):'–'}`,'Select any date in the calendar or chart.',spot)+panel('Daily start-up calendar','',cal,'s6')+panel('Start-up trend','',trend(A.daily),'s6')
 +panel('By line group','Planned pcs and styles.',comp(E,e=>'Line '+e.group),'s6')+panel('By buyer','',comp(E,e=>e.buyer||'No buyer'),'s6')+panel('By SMV class','',comp(E,e=>e.cls),'s6')+panel('By special process','An entry with two processes appears under both.',comp(E,e=>e.tags.length?e.tags:['None listed']),'s6')
 +panel('Daily table','',table('daily',[['Date',d=>d.d,d=>dd(d.d)],['New styles',d=>d.styles,null,1],['Entries',d=>d.entries,null,1],['Qty',d=>d.qty,d=>nf(d.qty),1],['% styles',d=>d.ps,d=>pc(d.ps),1],['% qty',d=>d.pq,d=>pc(d.pq),1],['Cum. % styles',d=>d.cps,d=>pc(d.cps),1],['Cum. % qty',d=>d.cpq,d=>pc(d.cpq),1]],A.daily))},
smv:()=>{const t=A.th,H=E.filter(hi),q=(title,list,sub='')=>panel(title,sub,table('q'+title,cols('style line smv qty bulk st proc'),list),'s6'),bs=[...H].sort((a,b)=>b.smv-a.smv);
 return panel('SMV classification',`Percentiles of style-level SMV Sew in ${mName(S.month)}, recalculated for every plan: Low ≤ ${f2(t.p25)} (P25), Medium ≤ ${f2(t.p75)} (P75), High ≤ ${f2(t.p90)} (P90), Very High above ${f2(t.p90)}. A high SMV alone does not make a style Critical.`,scatter(E))
 +panel('SMV ranking','Select a column heading to sort.',`<div class="row"><input id="q" placeholder="Find style, buyer or process" value="${esc(S.q)}"></div>`+table('rank',cols('style line buyer smv cls qty bulk psfd dely tier why'),[...E].sort((a,b)=>b.smv-a.smv).filter(e=>(e.desc+e.buyer+e.proc).toLowerCase().includes(S.q.toLowerCase()))))
 +q('Highest SMV styles',[...E].sort((a,b)=>b.smv-a.smv).slice(0,8))+q('Highest SMV starting in days 1–7',E.filter(e=>+e.bulk.slice(8)<=7).sort((a,b)=>b.smv-a.smv))
 +q('High SMV with large volume',bs.filter(e=>e.qty>=A.q75),`Qty ≥ ${nf(A.q75)} pcs (P75 of entries).`)+q('High SMV with special process',bs.filter(e=>e.tags.some(t=>t!=='Non wash')))+q('High SMV and TIGHT',bs.filter(e=>e.status==='TIGHT'))+q('High SMV on two or more lines',bs.filter(e=>e.lines.length>1))},
lines:()=>{const L=by(E,e=>e.group).map(([g,l])=>{const n=uniq(l.flatMap(e=>e.lines)),sm=l.filter(e=>e.smv!=null);return{g,n,styles:uniq(l.map(e=>e.code)),ent:l.length,qty:sum(l,e=>e.qty),per:sum(l,e=>e.qty)/n,sam:sum(l,e=>e.sam)/n,avg:sum(sm,e=>e.qty*e.smv)/sum(sm,e=>e.qty),simple:sum(sm,e=>e.smv)/sm.length,max:Math.max(...sm.map(e=>e.smv)),hi:uniq(l.filter(hi).map(e=>e.code)),sp:uniq(l.filter(e=>e.tags.some(t=>t!=='Non wash')).map(e=>e.code)),ti:uniq(l.filter(e=>e.status==='TIGHT').map(e=>e.code)),bulk:l.map(e=>e.bulk).sort()[0],dely:l.map(e=>e.dely).filter(Boolean).sort().pop(),score:Math.max(...l.map(e=>e.score)),crit:l.filter(e=>e.tier==='Critical'||e.tier==='High').length}});
 const rank=(f,fmt)=>bars(L.map(x=>['Line '+x.g,f(x)]).sort((a,b)=>b[1]-a[1]),fmt);
 return panel('Line group comparison','Paired lines (e.g. 3A/3B) share one schedule; per-line values divide by the physical lines. “1 & 5” is the combined line. Average SMV is simple across entries.',table('lines',[['Line group',x=>x.g],['Physical lines',x=>x.n,null,1],['Styles',x=>x.styles,null,1],['Entries',x=>x.ent,null,1],['Qty total',x=>x.qty,x=>nf(x.qty),1],['Qty / line',x=>x.per,x=>nf(x.per),1],['Std. min / line',x=>x.sam,x=>nf(x.sam),1],['Avg SMV',x=>x.simple,x=>f2(x.simple),1],['Max SMV',x=>x.max,x=>f2(x.max),1],['High SMV',x=>x.hi,null,1],['Special proc.',x=>x.sp,null,1],['TIGHT',x=>x.ti,null,1],['First PSD Bulk',x=>x.bulk,x=>dd(x.bulk)],['Latest DELY',x=>x.dely,x=>dd(x.dely)],['Early IE prep',x=>x.crit,x=>x.crit?tag(x.crit+(x.crit>1?' entries':' entry'),'High'):'–']],L))
 +panel('Highest workload','Sewing standard minutes per physical line. This is load content, not capacity or difficulty.',rank(x=>x.sam),'s4')+panel('Most complex mix','High SMV styles + special-process styles + TIGHT styles.',rank(x=>x.hi+x.sp+x.ti),'s4')+panel('Most style transitions','Schedule entries starting in the month.',rank(x=>x.ent),'s4')
 +panel('Start-up heatmap','Planned pcs by line group and PSD Bulk date.',`<div class="tw"><table><thead><tr><th>Line</th>${A.daily.map(d=>`<th class="n">${d.day}</th>`).join('')}</tr></thead><tbody>${[...L].sort((a,b)=>a.g.localeCompare(b.g,undefined,{numeric:true})).map(x=>`<tr><td><b>${esc(x.g)}</b></td>${A.daily.map(d=>{const v=sum(E.filter(e=>e.group===x.g&&e.bulk===d.d),e=>e.qty);return `<td title="${nf(v)} pcs" style="${v?`background:color-mix(in srgb,var(--blue) ${20+60*Math.min(1,v/8000)}%,var(--panel))`:''}">${v?'●':''}</td>`}).join('')}</tr>`).join('')}</tbody></table></div>`)},
process:()=>{const tags=[...new Set(E.flatMap(e=>e.tags))],stat=tags.map(t=>{const l=E.filter(e=>e.tags.includes(t)&&e.smv!=null);return{t,n:l.length,st:uniq(l.map(e=>e.code)),q:sum(l,e=>e.qty),avg:sum(l,e=>e.smv)/l.length,hi:uniq(l.filter(hi).map(e=>e.code)),ti:uniq(l.filter(e=>e.status==='TIGHT').map(e=>e.code))}}).sort((a,b)=>b.q-a.q);
 const matrix=(keys,has,label)=>`<div class="tw"><table><thead><tr><th>${label}</th>${tags.map(t=>`<th class="n">${esc(t)}</th>`).join('')}</tr></thead><tbody>${keys.map(k=>`<tr><td>${esc(label==='PSD Bulk'?dd(k):k)}</td>${tags.map(t=>{const n=E.filter(e=>has(e,k)&&e.tags.includes(t)).length;return `<td class="n" style="${n?`background:color-mix(in srgb,var(--teal) ${Math.min(70,15+n*14)}%,var(--panel))`:''}">${n||''}</td>`}).join('')}</tr>`).join('')}</tbody></table></div>`;
 const NOTE={Smocking:'Potential constraint: smocking is an extra operation before assembly. Confirm machine availability and sample approval.',Embroidery:'Potential dependency on embroidery return timing. Confirm panel schedule.',Matching:'Potential cutting and sewing alignment issue. Agree standard before bulk.','Welt pocket':'Potential skill and machine requirement. Check operator capability.','Denim wash':'Potential external wash lead time and shade variation. Align slot and approval.',Washing:'Potential WIP accumulation between sewing and finishing. Align wash slot.',Prewash:'Potential material readiness dependency before cutting. Confirm prewashed fabric date.',HTL:'Heat-transfer label step. Confirm machine setting and label arrival.','Non wash':'No wash step listed.'};
 return panel('Process distribution','Planned pcs; one entry can carry several processes.',bars(stat.map(x=>[x.t,x.q,x.st+' style(s)'])),'s5')
 +panel('Process vs SMV and delivery','',table('pv',[['Process',x=>x.t],['Styles',x=>x.st,null,1],['Entries',x=>x.n,null,1],['Avg SMV',x=>x.avg,x=>f2(x.avg),1],['High SMV styles',x=>x.hi,null,1],['TIGHT styles',x=>x.ti,null,1],['IE observation (potential risk)',x=>NOTE[x.t]||'Review requirement.',null,0,1]],stat),'s7')
 +panel('Process by line group','Count of entries.',matrix(A.groups.filter(g=>E.some(e=>e.group===g)),(e,k)=>e.group===k,'Line group'),'s6')+panel('Process by start-up date','Count of entries.',matrix([...new Set(E.map(e=>e.bulk))],(e,k)=>e.bulk===k,'PSD Bulk'),'s6')
 +panel('Combinations needing extra preparation','Two or more processes, or a special process on a High SMV style.',table('pc',cols('style line proc smv cls qty bulk st'),E.filter(e=>{const n=e.tags.filter(t=>t!=='Non wash').length;return n>1||(n&&hi(e))})))},
delivery:()=>{const T=E.filter(e=>e.status==='TIGHT'),rows=E.map(e=>({...e,a:e.psfd?C.days(e.bulk,e.psfd):null,b:e.dely&&e.psfd?C.days(e.psfd,e.dely):null,c:e.pcd?C.days(e.pcd,e.bulk):null}));
 const flag=r=>[r.b<0?'DELY before PSFD':'',r.b===0?'DELY same day as PSFD':'',r.c!=null&&r.c<=0&&r.c>-180?'PCD on or after PSD Bulk':'',r.c!=null&&r.c<=-180?'PCD '+r.pcd+' is months after PSD Bulk, check the year in the source':'',r.c!=null&&r.c>120?'PCD far from PSD Bulk, check year':''].filter(Boolean);
 const dc=[['Style',r=>r.code],K.line,['PCD',r=>r.pcd||'',r=>r.pcd?dd(r.pcd)+(r.pcd.slice(0,4)===S.month.slice(0,4)?' '+r.pcd.slice(2,4):''):'–'],K.bulk,K.psfd,K.dely,['Bulk→PSFD (days)',r=>r.a,r=>r.a??'–',1],['PSFD→DELY (days)',r=>r.b,r=>r.b??'–',1],['PCD→Bulk (days)',r=>r.c,r=>r.c??'–',1],K.st,['Timeline flag',r=>flag(r).join('; '),null,0,1]];
 return panel('TIGHT vs ON TIME','Status comes from the source column STATUS DEL. Day gaps below are calendar-day timeline indicators, not lead times.',bars([['TIGHT entries',T.length,nf(sum(T,e=>e.qty))+' pcs'],['ON TIME entries',E.filter(e=>e.status==='ON TIME').length,nf(sum(E.filter(e=>e.status==='ON TIME'),e=>e.qty))+' pcs']]),'s5')
 +panel('High SMV and TIGHT: follow up first','',table('ht',cols('style line smv qty bulk dely'),T.filter(hi)),'s7')+panel('Timeline','Sorted by PSD Bulk.',timeline(E))
 +panel('Unusual or compressed timelines','',table('flag',dc,rows.filter(r=>flag(r).length)))+panel('All TIGHT entries','',table('tight',dc,rows.filter(r=>r.status==='TIGHT')))},
plan:()=>{const tiers=['Critical','High','Medium','Normal'],T=top();
 const when=e=>`${dd(e.prepBy)} (H-${e.lead})${e.prepBy<=today&&e.bulk>=today?' · '+tag('Due now','TIGHT'):e.bulk<today?' · start date passed':''}`;
 const matrix=`<div class="matrix">${tiers.map(t=>{const l=T.filter(e=>e.tier===t);return `<div class="col"><h3>${tag(t+' priority',t)} ${l.length}</h3>${l.map(e=>`<div class="item"><b>${esc(e.code)}</b> · line ${esc(e.group)}<br>${esc(e.why)}<br><span class="note">${esc(e.actions[0])}<br>Prepare by ${when(e)}</span></div>`).join('')||'<div class="note">None</div>'}</div>`}).join('')}</div>`;
 const acts=tracker();
 return panel('Priority matrix','Proposed by scoring, to be confirmed by IE.',matrix)
 +panel('Management action tracker',S.dbState==='ok'?'Status changes are saved and shared.':'Status changes are kept for this visit only.',`<div class="row">${S.dl?'<button id="csv">Download tracker (CSV)</button>':''}</div>`+table('acts',[['Priority',a=>tiers.indexOf(a.p),a=>tag(a.p)],['Issue',a=>a.issue,null,0,1],['Style / Line',a=>a.sl],['Recommended action',a=>a.act,null,0,1],['Responsible',a=>a.fn],['By',a=>a.by,a=>a.by?dd(a.by):'–'],['Status',a=>S.actions[a.id]||'Open',a=>`<select data-act="${a.id}">${['Open','In progress','Done'].map(o=>`<option ${o===(S.actions[a.id]||'Open')?'selected':''}>${o}</option>`).join('')}</select>`]],acts))
 +panel('Pre-production readiness checklist','For every Critical and High entry before PSD Bulk.','<ul class="ins"><li>SMV reviewed and operation breakdown issued</li><li>Machines and attachments confirmed by Mechanic</li><li>Critical operations identified; operator skill matrix checked</li><li>Line balancing layout prepared</li><li>Special process slot and approvals confirmed</li></ul>','s6')
 +panel('First-day and early production monitoring','Planned targets from the source; no actual output is in this file.','<ul class="ins"><li>First-day output against planned target per shift (TIS)</li><li>Hourly achievement and initial efficiency against planned EFF</li><li>Bottleneck operation and WIP build-up, checked at least twice per shift</li><li>Quality, rework and first-output inspection</li></ul>','s6')
 +panel('Planned line set-up for Critical and High entries','Values as planned in the source.',table('mp',[...cols('style line'),['Planned MP',e=>e.mp,e=>nf(e.mp),1],['Planned EFF',e=>e.eff,e=>e.eff==null?'–':Math.round(e.eff*100)+'%',1],['TIS (pcs/shift)',e=>e.tis,e=>nf(e.tis),1],K.smv,K.bulk],T.filter(e=>e.score>=45)))
 +panel('How priority is scored','Analytical assumptions, not company standards. Adjust with management if needed.','<ul class="ins"><li>SMV class: Very High 35, High 25, Medium 10</li><li>Quantity: top quarter of entries 15, above median 8</li><li>Process (capped 20): smocking 12, embroidery 10, matching 8, welt pocket 8, denim wash 6, HTL 4, wash or prewash 3</li><li>TIGHT 20; DELY before PSFD +8; starts in days 1–7 +10; two or more physical lines +5</li><li>Critical: score ≥ 60 with at least three kinds of factor. High ≥ 45. Medium ≥ 30. Preparation window: 7, 5, 3 and 1 calendar days before PSD Bulk.</li></ul>')},
data:()=>dataView()};
function tracker(){const out=[],hash=s=>{let h=5381;for(const c of s)h=(h*33^c.charCodeAt(0))>>>0;return h.toString(36)},add=(p,issue,sl,act,fn,by)=>out.push({id:S.month+'-'+hash(issue.slice(0,40)+sl+act),p,issue,sl,act,fn,by});
 top().filter(e=>e.tier==='Critical'||e.tier==='High').forEach(e=>{const sl=`${e.code} / line ${e.group} / ${dd(e.bulk)}`;
  add(e.tier,e.why,sl,e.cls==='High'||e.cls==='Very High'?'Method study, operation breakdown and pre-balancing; identify bottleneck operations':'Review operation breakdown and balancing for the schedule risk','IE',e.prepBy);
  add(e.tier,'Start-up readiness',sl,'Confirm machines, attachments and settings'+(e.tags.length?' for '+e.proc:''),'Mechanic',e.prepBy);
  if(e.tags.some(t=>t!=='Non wash'))add(e.tier,'Special process: '+e.proc,sl,'Confirm process slot, approval and return timing','Preparation',e.prepBy);
  if(e.tags.includes('Matching')||e.tags.includes('Embroidery'))add(e.tier,'Visual standard risk',sl,'Approve standard and first output','Quality',e.bulk);
  add(e.tier,'First-day ramp-up',sl,'Hourly output, WIP and rework monitoring from the first shift','Production',e.bulk)});
 const inv=E.filter(e=>e.dely&&e.psfd&&e.dely<e.psfd);if(inv.length)add('High','DELY earlier than PSFD',inv.map(e=>e.code+' / '+e.group).join(', '),'Confirm dates; agree split shipment or re-sequence','Preparation',null);
 if(E.length&&E.every(e=>!e.prep))add('Medium','PSD Prep not filled in the plan','All styles','Add PSD Prep dates to the monthly line plan','Preparation',null);
 return out}

/* ---------- data, upload, month comparison ---------- */
function dataView(){const u=S.up,months=[...new Set(S.plans.map(p=>p.month))].sort();
 const cmp=months.map(m=>{const v=versions(m),p=v[v.length-1],a=C.analyze(rowsOf(p),m),es=a.entries;return{m,v:p.version,st:a.codes.length,en:es.length,q:a.total,first:a.daily.find(d=>d.entries),hi:uniq(es.filter(hi).map(e=>e.code)),ti:uniq(es.filter(e=>e.status==='TIGHT').map(e=>e.code)),cr:es.filter(e=>e.tier==='Critical').length,p75:a.th.p75}});
 let up=`<div class="row"><input type="file" id="file" accept=".xlsx,.xls,.xlsm" aria-label="Choose monthly production plan"></div>`;
 if(S.dbState!=='ok')up+=`<p class="warn">${S.dbState==='connecting'?'Connecting to storage…':'Saved history is not available in this view. You can preview a file, but it cannot be saved.'}</p>`;
 if(u){if(u.err)up+=`<p class="warn">${esc(u.err)}</p>`;
  if(u.aoa){const hs=C.headers(u.aoa,u.h);up+=`<div class="row"><label>Sheet <select id="sheet">${u.wb.SheetNames.map(n=>`<option ${n===u.sheet?'selected':''}>${esc(n)}</option>`).join('')}</select></label><label>Header row <input id="hrow" type="number" min="1" value="${u.h+1}" style="width:80px"></label><label>Plan month <input id="umonth" type="month" value="${esc(u.month)}"></label></div>
  <h2>Column mapping</h2><p class="sub">Detected from header names. Correct any field that points to the wrong column.</p><div class="map">${C.FIELDS.map(([k,l,,req])=>`<label>${l}${req?' *':''}<select data-map="${k}"><option value="-1">Not mapped</option>${hs.map(x=>`<option value="${x.c}" ${u.map[k]===x.c?'selected':''}>${esc(XLSX.utils.encode_col(x.c)+' · '+(x.label||'(blank)'))}</option>`).join('')}</select></label>`).join('')}</div>`;
   const r=u.res;up+=`<h2 style="margin-top:14px">Validation</h2>${r.errors.map(e=>`<p class="warn">Blocked: ${esc(e)}</p>`).join('')}<p>${r.a?`<b>${r.a.codes.length}</b> style codes · <b>${r.a.entries.length}</b> entries · <b>${nf(r.a.total)}</b> pcs in ${mName(u.month)} · ${r.rows.length} schedule rows read`:''}</p>${r.issues.length?`<details><summary>${r.issues.length} warning(s)</summary><ul class="ins">${r.issues.slice(0,80).map(i=>`<li>${esc(i)}</li>`).join('')}</ul></details>`:'<p class="note">No row warnings.</p>'}
   <h2>Preview (first 10 entries)</h2>${r.a?table('prev',[['Style',e=>e.code],['Line',e=>e.group],['Buyer',e=>e.buyer],['SMV',e=>e.smv,e=>f2(e.smv),1],['Qty',e=>e.qty,e=>nf(e.qty),1],['PSD Bulk',e=>e.bulk],['PSFD',e=>e.psfd],['DELY',e=>e.dely],['Status',e=>e.status]],r.a.entries.slice(0,10)):''}
   <div class="row" style="margin-top:10px"><label><input type="checkbox" id="ok" ${u.ok?'checked':''}> I checked the preview and want to save this as a new version</label><button class="pri" id="save" ${u.ok&&!r.errors.length&&S.dbState==='ok'&&!u.busy?'':'disabled'}>${u.busy?'Saving…':'Save plan'}</button><button id="cancel">Cancel</button></div>`}}
 if(S.saved)up+=`<p class="warn">${esc(S.saved)}</p>`;
 return panel('Upload a monthly production plan','Excel line plan in the same style as DRESS 2. Each save adds a version; earlier months and versions stay unchanged.',up)
 +panel('Month comparison','Latest version of each month.',table('cmp',[['Month',x=>x.m,x=>mName(x.m)],['Version',x=>x.v,null,1],['Styles',x=>x.st,null,1],['Entries',x=>x.en,null,1],['Qty',x=>x.q,x=>nf(x.q),1],['First start',x=>x.first?.d,x=>x.first?.d||'–'],['High SMV styles',x=>x.hi,null,1],['TIGHT styles',x=>x.ti,null,1],['Critical entries',x=>x.cr,null,1],['SMV P75',x=>x.p75,x=>f2(x.p75),1]],cmp)+(months.length<2?'<p class="note">Upload another month to compare.</p>':''))
 +panel('Saved plan history','',table('hist',[['Month',p=>p.month],['Version',p=>p.version,null,1],['Uploaded',p=>p.uploadedAt,p=>esc(String(p.uploadedAt).slice(0,10))],['File',p=>p.fileName],['Sheet',p=>p.sheet||''],['Note',p=>p.note||'',null,0,1]],S.plans))
 +panel('Data structure','What is stored for each saved plan.','<ul class="ins"><li><b>plans</b>: month, version, upload date, file, sheet, duplicate fingerprint, warnings (monthly snapshot)</li><li><b>line allocations and production dates</b>: one record per schedule row inside the snapshot (line, style, qty, SMV, PCD, PSD Prep, PSD Bulk, PSFD, DELY, status)</li><li><b>styles</b>: style master with first and last month seen</li><li><b>risk</b>: assessment per entry at the time of saving</li><li><b>actions</b>: tracker status</li></ul>')}
function revalidate(){const u=S.up;const p=C.parse(u.aoa,u.h,u.map),errors=[];
 C.FIELDS.filter(f=>f[3]&&u.map[f[0]]<0).forEach(f=>errors.push(`Required column “${f[1]}” is not mapped.`));
 let a=null;if(!errors.length){a=C.analyze(p.rows,u.month);if(!/^\d{4}-\d{2}$/.test(u.month))errors.push('Choose the plan month.');else if(!a.entries.length)errors.push('No row has a PSD Bulk date in '+mName(u.month)+'.')}
 const h=C.hash(p.rows),dup=S.plans.find(x=>x.month===u.month&&x.hash===h);if(dup)errors.push(`This data is identical to ${mName(u.month)} version ${dup.version} already saved.`);
 u.res={rows:p.rows,issues:p.issues,errors,a,hash:h};u.ok=false}
function loadSheet(name,hrow){const u=S.up;u.sheet=name;u.aoa=XLSX.utils.sheet_to_json(u.wb.Sheets[name],{header:1,raw:true,defval:null});
 const h=hrow??C.findHeader(u.aoa);u.h=h<0?0:h;u.map=C.autoMap(C.headers(u.aoa,u.h));u.err=h<0?'Header row not found automatically. Set the header row and map the columns.':'';
 if(!u.month){const t=C.norm((u.aoa[0]||[]).join(' ')),mi=MN.findIndex(m=>t.includes(m.toUpperCase())),y=t.match(/'(\d\d)|\b(20\d\d)\b/);
  const c=C.monthsIn(C.parse(u.aoa,u.h,u.map).rows);u.month=mi>=0&&y?`${y[2]||'20'+y[1]}-${String(mi+1).padStart(2,'0')}`:Object.keys(c).sort((a,b)=>c[b]-c[a])[0]||''}
 revalidate()}
async function readFile(f){S.saved='';if(!window.XLSX){S.up={err:'The Excel reader did not load. Reload the page and try again.'};return render()}
 try{const wb=XLSX.read(await f.arrayBuffer(),{type:'array'});S.up={wb,name:f.name,month:''};
  const sn=wb.SheetNames.find(n=>C.findHeader(XLSX.utils.sheet_to_json(wb.Sheets[n],{header:1,raw:true}))>=0)||wb.SheetNames[0];loadSheet(sn)}catch(e){S.up={err:'This file could not be read. Upload an .xlsx line plan. '+e.message}}render()}
async function save(){const u=S.up;if(!u?.res||u.res.errors.length||!S.db||u.busy)return;u.busy=true;render();
 const v=Math.max(0,...versions(u.month).map(p=>p.version))+1,id=`${u.month}-v${v}-${Date.now().toString(36)}`;
 try{const a=u.res.a,now=new Date().toISOString();
  await S.db.doc('plans/'+id).set({month:u.month,version:v,uploadedAt:now,fileName:u.name,sheet:u.sheet,hash:u.res.hash,issues:u.res.issues.slice(0,100),rowsJson:JSON.stringify(u.res.rows),note:''});
  let extra='';try{await S.db.doc('risk/'+id).set({month:u.month,itemsJson:JSON.stringify(a.entries.map(e=>({code:e.code,group:e.group,bulk:e.bulk,score:e.score,tier:e.tier,cls:e.cls}))),thresholds:a.th});
   for(const c of a.codes){const e=a.entries.find(x=>x.code===c),ref=S.db.doc('styles/'+c.replace(/[^A-Za-z0-9_-]/g,'_')),o=await ref.get(),d=o.exists?o.data():{};
    await ref.set({code:c,buyer:e.buyer,smv:e.smv,firstMonth:d.firstMonth&&d.firstMonth<u.month?d.firstMonth:u.month,lastMonth:d.lastMonth&&d.lastMonth>u.month?d.lastMonth:u.month})}}
  catch(x){extra=' The plan is saved, but the style master or risk record could not be written ('+(x.code||x.message)+').'}
  S.month=u.month;S.ver=id;S.up=null;S.saved=`Saved ${mName(u.month)} version ${v}.`+extra}
 catch(e){u.busy=false;u.err='Save failed: '+(e.code||e.message||'no permission to write')+'. Nothing was changed.'}render()}

/* ---------- render + events ---------- */
function opts(el,list,val){el.innerHTML=list.map(([v,l])=>`<option value="${esc(v)}" ${v===val?'selected':''}>${esc(l)}</option>`).join('')}
function render(){
 const months=[...new Set(S.plans.map(p=>p.month))].sort();if(!months.includes(S.month))S.month=months[months.length-1];
 const p=plan();S.ver=p.id;const rows=rowsOf(p),full=C.analyze(rows,S.month);
 E=full.entries.filter(e=>(!S.line||e.group===S.line)&&(!S.buyer||e.buyer===S.buyer)&&(!S.status||e.status===S.status));
 /* filtered denominators; risk classes stay based on the whole month */
 const codes=[...new Set(E.map(e=>e.code))],total=sum(E,e=>e.qty),first={};codes.forEach(c=>first[c]=E.filter(e=>e.code===c).map(e=>e.bulk).sort()[0]);let cs=0,cq=0;
 const daily=full.daily.map(d=>{const L=E.filter(e=>e.bulk===d.d),s=codes.filter(c=>first[c]===d.d).length,q=sum(L,e=>e.qty);cs+=s;cq+=q;return{...d,styles:s,entries:L.length,qty:q,ps:codes.length?s/codes.length:0,pq:total?q/total:0,cps:codes.length?cs/codes.length:0,cpq:total?cq/total:0}});
 A={...full,codes,total,daily,carryQty:S.line||S.buyer||S.status?0:full.carryQty};
 opts($('fm'),months.map(m=>[m,mName(m)]),S.month);opts($('fv'),versions(S.month).map(x=>[x.id,`v${x.version} · ${String(x.uploadedAt).slice(0,10)}`]),S.ver);
 opts($('fl'),[['','All'],...full.groups.sort((a,b)=>a.localeCompare(b,undefined,{numeric:true})).map(g=>[g,g])],S.line);opts($('fb'),[['','All'],...[...new Set(full.entries.map(e=>e.buyer))].filter(Boolean).sort().map(g=>[g,g])],S.buyer);opts($('fs'),[['','All'],['ON TIME','ON TIME'],['TIGHT','TIGHT']],S.status);
 $('ttl').textContent=mName(S.month).toUpperCase();$('src').textContent=`Source: ${p.fileName} · sheet ${p.sheet||'–'} · version ${p.version}, loaded ${String(p.uploadedAt).slice(0,10)}${p.note?' · '+p.note:''} · planned data, no actual output`;
 $('nav').innerHTML=TABS.map(([k,l])=>`<a href="#${k}" class="${k===S.tab?'on':''}">${l}</a>`).join('');
 const y=scrollY;try{$('view').innerHTML=(S.tab!=='data'&&!E.length)?'<div class="p empty">No entries match these filters. Set the filters back to All.</div>':V[S.tab]()}catch(e){$('view').innerHTML=`<div class="p">This view could not be drawn: ${esc(e.message)}</div>`}scrollTo(0,y)}
function route(){const h=location.hash.slice(1);S.tab=TABS.some(t=>t[0]===h)?h:'overview'}
addEventListener('hashchange',()=>{route();render();scrollTo(0,0)});
document.addEventListener('click',e=>{const t=e.target.closest('[data-day],[data-c],#save,#cancel,#csv');if(!t)return;
 if(t.dataset.day){S.day=t.dataset.day;if(S.tab!=='startup'){location.hash='startup'}else render()}
 else if(t.dataset.c!==undefined){const id=t.dataset.t,c=+t.dataset.c,s=S.sort[id];S.sort[id]=[c,s&&s[0]===c?-s[1]:1];render()}
 else if(t.id==='save')save();else if(t.id==='cancel'){S.up=null;render()}
 else if(t.id==='csv'){const q=v=>'"'+String(v??'').replace(/^([=+\-@])/,"'$1").replace(/"/g,'""')+'"';const csv=[['Priority','Issue','Style/Line','Action','Responsible','By','Status'],...tracker().map(a=>[a.p,a.issue,a.sl,a.act,a.fn,a.by||'',S.actions[a.id]||'Open'])].map(r=>r.map(q).join(',')).join('\n');S.dl.save({filename:`IE action tracker ${S.month}.csv`,data:'\ufeff'+csv}).catch(()=>{})}});
document.addEventListener('keydown',e=>{if(e.key==='Enter'&&e.target.dataset.c!==undefined)e.target.click()});
document.addEventListener('change',e=>{const t=e.target,f={fm:'month',fv:'ver',fl:'line',fb:'buyer',fs:'status'}[t.id];
 if(f){S[f]=t.value;if(f==='month'){S.ver=null;S.line=S.buyer=S.status='';S.day=null}render()}
 else if(t.id==='file'&&t.files[0])readFile(t.files[0]);
 else if(t.id==='sheet'){S.up.month='';loadSheet(t.value);render()}
 else if(t.id==='hrow'){loadSheet(S.up.sheet,Math.max(0,t.value-1));render()}
 else if(t.id==='umonth'){S.up.month=t.value;revalidate();render()}
 else if(t.dataset.map){S.up.map[t.dataset.map]=+t.value;revalidate();render()}
 else if(t.id==='ok'){S.up.ok=t.checked;render()}
 else if(t.dataset.act){const id=t.dataset.act;S.actions[id]=t.value;if(S.db)S.db.doc('actions/'+id).set({status:t.value}).catch(()=>{S.saved='Status could not be saved.'})}});
document.addEventListener('input',e=>{if(e.target.id==='q'){S.q=e.target.value;const p=e.target.selectionStart;render();const q=$('q');q.focus();q.setSelectionRange(p,p)}});
init();
})();