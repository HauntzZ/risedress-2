/* Parsing + analytics. Shared by the page and the Node test. */
(function(g){
const FIELDS=[
 ['line','Line',['LN','LINE'],1],['buyer','Buyer',['ORDER','BUYER'],1],['desc','Style / Color',['STYLE'],1],
 ['proc','Special Process',['SPECIAL PROCESS'],0],['ordQty','Order Qty',['ORDER QTY'],0],['qty','Qty per Line',['QTY PER LINE','QTY LINE PLAN','QTY PLAN'],1],
 ['smvAsm','SMV Assembly',['SMV ASSEMBLY'],0],['smv','SMV Sew',['SMV SEW'],1],['smvCut','SMV Cutting',['SMV CUTT','SMV CUTTING'],0],['smvTot','SMV Sew + Cutting',['SMV SEW + CUTT','SMV SEW + CUTTING'],0],
 ['tis','Target / shift (TIS)',['TIS'],0],['mp','Manpower (plan)',['MP'],0],['eff','Efficiency (plan)',['PLAN','EFF'],0],
 ['pcd','PCD',['PCD'],0],['prep','PSD Prep',['PSD PREP'],0],['bulk','PSD Bulk',['PSD BULK'],1],['psfd','PSFD',['PSFD'],1],['dely','Delivery (DELY)',['DELY','DELIVERY'],1],
 ['variance','Variance (days)',['VAR'],0],['status','Delivery Status',['STATUS DEL','STATUS'],0]];
const norm=s=>String(s==null?'':s).replace(/\s+/g,' ').trim().toUpperCase();
function findHeader(aoa){for(let i=0;i<Math.min(aoa.length,40);i++){const n=(aoa[i]||[]).map(norm);if(n.includes('STYLE')&&n.includes('PSD BULK'))return i}return -1}
function headers(aoa,h){const a=aoa[h]||[],b=aoa[h+1]||[],n=Math.min(Math.max(a.length,b.length),80),out=[];
 for(let c=0;c<n;c++){const t=norm(a[c]),s=typeof b[c]==='string'?norm(b[c]):'';out.push({c,top:t,sub:s,label:[t,s].filter(Boolean).join(' / ')})}return out}
function autoMap(hs){const m={};for(const[k,,al]of FIELDS){let hit=null;for(const a of al){hit=hs.find(x=>x.top===a)||hs.find(x=>x.sub===a&&(k==='eff'));if(hit)break}m[k]=hit?hit.c:-1}return m}
const iso=v=>{if(typeof v!=='number'||v<30000||v>80000)return null;return new Date(Math.round((v-25569)*864e5)).toISOString().slice(0,10)};
const num=v=>{if(typeof v==='number')return isFinite(v)?v:null;if(typeof v!=='string'||!v.trim())return null;const p=v.includes('%'),x=Number(v.replace(/[,%\s]/g,''));return isFinite(x)?(p?x/100:x):null};
const groupOf=l=>{l=String(l).trim();if(l==='1/5'||l==='5/1')return '1 & 5';const m=l.match(/^(\d+)/);return m?m[1]:l};
function parse(aoa,h,map){const rows=[],issues=[];
 for(let i=h+1;i<aoa.length;i++){const r=aoa[i]||[],get=k=>map[k]>=0?r[map[k]]:undefined;
  const line=get('line'),desc=get('desc');if(line==null||line===''||desc==null||String(desc).trim()==='')continue;
  if(!/^\s*\d/.test(String(line)))continue;
  const o={row:i+1,line:String(line).trim(),desc:String(desc).trim()};o.group=groupOf(o.line);o.code=o.desc.split('\n')[0].trim();
  o.buyer=String(get('buyer')??'').trim()||null;o.proc=String(get('proc')??'').replace(/\s+/g,' ').trim()||null;if(o.proc==='-')o.proc=null;
  for(const k of['ordQty','qty','smvAsm','smv','smvCut','smvTot','tis','mp','eff','variance'])o[k]=num(get(k));
  for(const k of['pcd','prep','bulk','psfd','dely']){const v=get(k);o[k]=iso(v);if(v!=null&&v!==''&&!o[k])issues.push(`Row ${i+1}: ${k.toUpperCase()} is not a date (${String(v).slice(0,20)})`)}
  o.status=norm(get('status'))||null;
  if(!o.bulk){issues.push(`Row ${i+1}: no PSD Bulk date, excluded from month views`)}
  if(o.qty==null)issues.push(`Row ${i+1}: quantity missing`);
  if(o.smv==null)issues.push(`Row ${i+1}: SMV Sew missing`);
  rows.push(o)}
 const seen={};for(const o of rows){const k=[o.line,o.desc,o.qty,o.bulk].join('|');if(seen[k])issues.push(`Rows ${seen[k]} and ${o.row}: identical line, style, qty and PSD Bulk (possible duplicate)`);else seen[k]=o.row}
 return{rows,issues}}
function hash(rows){const s=JSON.stringify(rows.map(o=>[o.line,o.desc,o.ordQty,o.qty,o.smv,o.proc,o.bulk,o.psfd,o.dely,o.status]));let h=2166136261;for(let i=0;i<s.length;i++){h^=s.charCodeAt(i);h=Math.imul(h,16777619)}return(h>>>0).toString(16)}
function monthsIn(rows){const c={};rows.forEach(r=>{if(r.bulk){const m=r.bulk.slice(0,7);c[m]=(c[m]||0)+1}});return c}
const quant=(a,p)=>{if(!a.length)return null;const s=[...a].sort((x,y)=>x-y),i=(s.length-1)*p,l=Math.floor(i);return s[l]+(s[Math.ceil(i)]-s[l])*(i-l)};
const PROCS=[['Smocking',/SMOCK/],['Embroidery',/EMBRO/],['Matching',/MATCH/],['Welt pocket',/WELT/],['Denim wash',/DENIM/],['Prewash',/PRE ?WASH/],['HTL',/HTL/]];
function procTags(p){if(!p)return[];const u=p.toUpperCase(),t=PROCS.filter(x=>x[1].test(u)).map(x=>x[0]);
 const rest=u.replace(/NON ?WASH/g,'').replace(/PRE ?WASH/g,'').replace(/DENIM WASH|WASHING DENIM/g,'');if(/WASH/.test(rest))t.push('Washing');if(/NON ?WASH/.test(u))t.push('Non wash');return t}
const days=(a,b)=>Math.round((Date.parse(b)-Date.parse(a))/864e5);
const addD=(d,n)=>new Date(Date.parse(d)+n*864e5).toISOString().slice(0,10);
const HARD={Smocking:12,Embroidery:10,Matching:8,'Welt pocket':8,'Denim wash':6,Washing:3,Prewash:3,HTL:4,'Non wash':0};
function analyze(rows,month){
 const inM=rows.filter(r=>r.bulk&&r.bulk.startsWith(month)),start=month+'-01';
 const map=new Map();for(const r of inM){const k=r.group+'|'+r.desc+'|'+r.ordQty;(map.get(k)||map.set(k,[]).get(k)).push(r)}
 const entries=[...map].map(([key,R])=>{const f=R[0],mn=k=>R.map(x=>x[k]).filter(Boolean).sort()[0]||null,mx=k=>R.map(x=>x[k]).filter(Boolean).sort().pop()||null;
  const lines=[...new Set(R.flatMap(x=>x.line==='1/5'?['1','5']:[x.line.split('/')[0].trim()]))];
  return{key,code:f.code,desc:f.desc,group:f.group,lines,buyer:f.buyer,proc:f.proc,tags:procTags(f.proc),ordQty:f.ordQty,
   qty:R.reduce((s,x)=>s+(x.qty||0),0),smv:f.smv,smvAsm:f.smvAsm,smvCut:f.smvCut,smvTot:f.smvTot,mp:f.mp,eff:f.eff,tis:f.tis,
   pcd:mn('pcd'),prep:mn('prep'),bulk:mn('bulk'),psfd:mx('psfd'),dely:mn('dely'),status:R.some(x=>x.status==='TIGHT')?'TIGHT':(f.status||null),
   carried:rows.some(x=>x.code===f.code&&x.bulk&&x.bulk<start)}})
  .sort((a,b)=>a.bulk.localeCompare(b.bulk)||a.group.localeCompare(b.group,undefined,{numeric:true}));
 const codes=[...new Set(entries.map(e=>e.code))];
 const codeSmv=codes.map(c=>Math.max(...entries.filter(e=>e.code===c&&e.smv!=null).map(e=>e.smv))).filter(isFinite);
 const th={p25:quant(codeSmv,.25),p75:quant(codeSmv,.75),p90:quant(codeSmv,.9)};
 const q50=quant(entries.map(e=>e.qty),.5),q75=quant(entries.map(e=>e.qty),.75);
 const cls=s=>s==null?'No data':s>th.p90?'Very High':s>th.p75?'High':s>th.p25?'Medium':'Low';
 for(const e of entries){e.cls=cls(e.smv);const F=[];
  const sp={'Very High':35,High:25,Medium:10}[e.cls];if(sp)F.push(['smv',sp,`${e.cls} SMV Sew ${e.smv.toFixed(2)}`]);
  if(e.qty>=q75)F.push(['vol',15,`Large volume ${Math.round(e.qty).toLocaleString('en-US')} pcs (top quarter)`]);else if(e.qty>=q50)F.push(['vol',8,`Above-median volume ${Math.round(e.qty).toLocaleString('en-US')} pcs`]);
  const pp=Math.min(20,e.tags.reduce((s,t)=>s+(HARD[t]||0),0));if(pp)F.push(['proc',pp,`Special process: ${e.proc}`]);
  if(e.status==='TIGHT')F.push(['del',20,'Delivery status TIGHT']);
  if(e.dely&&e.psfd&&e.dely<e.psfd)F.push(['del',8,`DELY is ${days(e.dely,e.psfd)} day(s) before PSFD`]);
  if(+e.bulk.slice(8)<=7)F.push(['time',10,'Starts in first week']);
  if(e.lines.length>1)F.push(['lines',5,`Runs on lines ${e.lines.join(' + ')}`]);
  e.factors=F;e.score=F.reduce((s,f)=>s+f[1],0);
  const fam=new Set(F.map(f=>f[0])).size;
  e.tier=e.score>=60&&fam>=3?'Critical':e.score>=45?'High':e.score>=30?'Medium':'Normal';
  e.lead={Critical:7,High:5,Medium:3,Normal:1}[e.tier];e.prepBy=addD(e.bulk,-e.lead);
  e.sam=e.smv!=null?e.smv*e.qty:null;
  const a=[];
  if(e.cls==='High'||e.cls==='Very High')a.push('Validate SMV with method study; prepare operation breakdown and pre-balance; identify bottleneck operations for investigation');
  if(e.tags.includes('Smocking'))a.push('Confirm smocking machine settings, capacity and sample approval before bulk');
  if(e.tags.includes('Embroidery'))a.push('Confirm embroidery schedule and panel return date');
  if(e.tags.includes('Matching'))a.push('Agree matching standard with Quality; check cutting and numbering method');
  if(e.tags.includes('Welt pocket'))a.push('Check welt pocket machine/attachment availability and operator skill');
  if(e.tags.some(t=>/wash/i.test(t)&&t!=='Non wash'))a.push('Align wash/prewash slot, shrinkage result and return timing');
  if(e.status==='TIGHT')a.push('Daily delivery follow-up; hourly output check from day 1');
  if(e.qty>=q75)a.push('Targeted skill assessment and line balancing before loading');
  if(!a.length)a.push('Standard start-up checklist and first-day output check');
  e.actions=a;
  e.why=F.length?F.map(f=>f[2]).join('; '):'No elevated factor in the source data'}
 const tot=entries.reduce((s,e)=>s+e.qty,0),first={};codes.forEach(c=>first[c]=entries.filter(e=>e.code===c).map(e=>e.bulk).sort()[0]);
 const nd=new Date(Date.UTC(+month.slice(0,4),+month.slice(5),0)).getUTCDate();let cs=0,cq=0;
 const daily=[...Array(nd)].map((_,i)=>{const d=month+'-'+String(i+1).padStart(2,'0'),E=entries.filter(e=>e.bulk===d),s=codes.filter(c=>first[c]===d).length,q=E.reduce((a,e)=>a+e.qty,0);cs+=s;cq+=q;
  return{d,day:i+1,styles:s,entries:E.length,qty:q,ps:codes.length?s/codes.length:0,pq:tot?q/tot:0,cps:codes.length?cs/codes.length:0,cpq:tot?cq/tot:0}});
 const carry=rows.filter(r=>r.bulk&&r.bulk<start&&r.psfd&&r.psfd>=start);
 return{month,entries,codes,total:tot,th,q50,q75,daily,first,carryQty:carry.reduce((s,r)=>s+(r.qty||0),0),
  lines:[...new Set(entries.flatMap(e=>e.lines))],groups:[...new Set(entries.map(e=>e.group))]}}
g.Core={FIELDS,findHeader,headers,autoMap,parse,hash,monthsIn,analyze,days,addD,norm}
})(typeof window==='undefined'?globalThis:window);