(() => {
'use strict';
// Agent network: replays an ai-office/2 scenario as a workflow graph. Each agent is a card, each handoff
// a bundle of fine strands (after Holten's edge bundling: strands that share a direction share a path), and
// the working agent's tools open in a column beside it. Every state is a function of the replay time, so
// the timeline can be scrubbed both ways.
const {profiles}=window.officeSquads;
const COLORS=['#0f7a55','#d9480f','#c2185b','#946c00','#1f6fd1','#5f45d8'];
const SEAL='#0f7a55',ALERT='#d92d20',PAPER='#fcfdfc',INK='#14231d';
const GLYPHS=window.officeIcons.roles;
const FLOW=[4,5,0,1,2,3];
// File tools from backend/app/tools/files.py. Only roles that may edit a draft get write tools.
const READ='read_file_lines',LIST='list_directory',GREP='grep_search',WRITE='write_file',PATCH='apply_search_replace_diff';
const TOOLS=[[READ,WRITE,PATCH],[READ,GREP],[LIST,READ],[READ,GREP],[LIST,READ],[LIST,GREP,READ]];
const SAY={
 outlook_list:'Xem thư đến',outlook_create_draft:'Tạo thư nháp',word_read:'Đọc tệp Word',word_create_draft:'Tạo bản nháp Word',
 notion_read:'Đọc trang Notion',docling_convert:'Trích nội dung tài liệu',browser_get_text:'Đọc trang web',run_in_sandbox:'Chạy thử trong sandbox',
 [READ]:'Đọc tệp',[LIST]:'Xem thư mục',[GREP]:'Tìm trong tệp',[WRITE]:'Viết bản nháp',[PATCH]:'Sửa từng phần',
 'task.scoped':'Chốt phạm vi','inputs.prepared':'Đầu vào đã sẵn sàng','work.started':'Giao việc','review.requested':'Gửi duyệt',
 'review.approved':'Duyệt','review.rejected':'Trả lại','work.retried':'Giao làm lại','delivery.started':'Cho phép bàn giao',
 'delivery.completed':'Bàn giao xong','human.required':'Cần người quyết định'
};
// How complete the deliverable is when a status is reached.
const FORMED={SCOPING:.15,READY:.38,WORKING:.4,IN_REVIEW:.8,CHANGES_REQUESTED:.46,APPROVED:.9,DELIVERING:.92,DELIVERED:1,WAITING_FOR_HUMAN:.46};
const host=document.getElementById('network');
host.innerHTML=`<div class="net-head"><p>Quy trình mô phỏng, không phải phiên chạy thật.</p>
<div class="net-controls"><label>Đội <select id="net-squad"></select></label><label>Kịch bản <select id="net-scenario"><option value="approve">Duyệt, rồi bàn giao</option><option value="reject">Trả lại 3 lần, chờ người</option></select></label><label>Tốc độ <select id="net-speed"><option value=".5">0,5×</option><option value="1" selected>1×</option><option value="2">2×</option></select></label><button type="button" class="primary" id="net-play">Phát</button></div></div>
<div class="net-stage"><canvas id="net-canvas" role="img" aria-label="Mạng lưới 3D nối sáu agent, công cụ và luồng bàn giao"></canvas>
<div class="net-now"><span id="net-role"></span><strong id="net-action"></strong><p id="net-detail"></p></div>
<div class="net-product"><span id="net-product"></span><strong id="net-formed"></strong></div></div>
<div class="net-panels">
<section><h2>Sự kiện <span id="net-count"></span></h2><ol id="net-log"></ol></section>
<section><h2>Thao tác theo vai trò</h2><div id="net-bars"></div></section>
<section><h2>Bàn giao <span id="net-hand-state"></span></h2><canvas id="net-hand" aria-hidden="true"></canvas><p id="net-hand-text"></p></section>
<section><h2>Tiến độ <span id="net-step"></span></h2><div class="net-progress"><strong id="net-percent">0%</strong><svg viewBox="0 0 80 80" aria-hidden="true" id="net-ring"></svg></div><div id="net-track"></div></section>
</div>
<div class="net-score">
<div class="net-lanes" id="net-lanes"></div>
<input type="range" id="net-seek" min="0" max="1000" value="0" aria-label="Tua quy trình"></div>`;
const by=id=>document.getElementById(id);
const canvas=by('net-canvas'),ctx=canvas.getContext('2d');
const squad=by('net-squad'),scenario=by('net-scenario'),speed=by('net-speed'),play=by('net-play'),seek=by('net-seek'),lanes=by('net-lanes');
for(const [key,[label]] of Object.entries(profiles))squad.add(new Option(label,key));
const icons=GLYPHS.map(d=>new Path2D(d));
const reduced=matchMedia('(prefers-reduced-motion: reduce)');
const TAU=Math.PI*2,clamp=(v,a=0,b=1)=>Math.max(a,Math.min(b,v)),ease=t=>t*t*(3-2*t),mix=(a,b,t)=>a+(b-a)*t;
const rgba=(hex,a)=>{const v=parseInt(hex.slice(1),16);return `rgba(${v>>16},${v>>8&255},${v&255},${a})`;};

/* ---------- Timeline ---------- */
const INTRO=1.6,PASS=2.4,OUTRO=2.2,PICK=.95;
const PICKS={skill:'Kỹ năng',plugin:'Plugin',mcp:'MCP'};
let kits=[],picked=[],roles=[],ops=[],passes=[],total=0,end=0;
function buildTimeline(){
 roles=profiles[squad.value][2];ops=[];passes=[];
 kits=roles.map((_,i)=>window.officeToolkits.for(squad.value,i));picked=roles.map(()=>null);
 const used=roles.map(()=>0);let t=INTRO,formed=0;
 const push=(op,dur)=>{ops.push({...op,start:t,end:t+dur});t+=dur;};
 const work=(role,n)=>{
  // The first time a role works, it chooses its skill, plugin and MCP server
  if(!picked[role]){picked[role]={};for(const kind in PICKS){push({role,label:PICKS[kind],pick:kind},PICK);picked[role][kind]=t-PICK*.4;}}
  const tools=[kits[role].tool,...TOOLS[role]];
  for(let k=0;k<n;k++)push({role,label:tools[used[role]++%tools.length]},.68+.12*((used[role]*7+role*3)%4));
 };
 for(const e of window.officeWorkflow.script(scenario.value)){
  const start=t;
  work(e.from,/started|retried|human/.test(e.type)?1:3);
  push({role:e.from,label:e.type,event:true,bad:e.type==='review.rejected'||e.type==='human.required'},.55);
  passes.push({from:e.from,to:e.to,type:e.type,status:e.status,begin:start,start:t,end:t+PASS,was:formed,now:FORMED[e.status]});
  formed=FORMED[e.status];t+=PASS;
 }
 work(3,3);end=t;total=t+OUTRO;
}
const opAt=t=>{let found=null;for(const o of ops)if(o.start<=t)found=o;return found;};
const passAt=t=>passes.find(p=>t>=p.start&&t<p.end);
function formedAt(t){
 let value=0;
 for(const p of passes){
  if(t<p.begin)break;
  value=p.now>=p.was?mix(p.was,p.now,clamp((t-p.begin)/(p.start-p.begin))):mix(p.was,p.now,ease(clamp((t-p.start+.35)/.7)));
 }
 return value;
}

/* ---------- Graph ---------- */
const HUB=[[-.05,.2,.6],[1.85,-1.4,.3],[3.75,.1,-.1],[2.05,1.65,-.5],[-3.1,.75,.1],[-1.75,-1.3,.3]];
// What feeds the work, on the left, and what comes out, on the right
const PORTS=[['Yêu cầu',-5.3,1.25,0],['Bộ nhớ chung',-5.2,-.35,.3],['Tài liệu',-4.6,-1.85,.2],['Sản phẩm',5.35,-.75,0]];
const FEEDS=[[0,4],[0,5],[1,4],[1,5],[1,0],[2,5],[2,0]]; // [port, agent]
const NEAR=44;                                          // small points around each agent
let seed=1;const rnd=()=>(seed=seed*16807%2147483647)/2147483647;
const X=[],Y=[],Z=[],around=[],port=[];                  // points 0-5 are the agents
const point=(x,y,z)=>X.push(x)&&Y.push(y)&&Z.push(z)-1;
let strands=[];
HUB.forEach(h=>point(...h));
PORTS.forEach(([,...at])=>port.push(point(...at)));
seed=90210;
for(let i=0;i<6;i++){
 around.push(Array.from({length:NEAR},(_,k)=>{
  // A sunflower layout is even in every direction; a little noise keeps it from looking printed
  const a=k*2.39996+rnd()*.35,d=.42+.78*Math.sqrt((k+.5)/NEAR)+rnd()*.12;
  return point(HUB[i][0]+Math.cos(a)*d*1.25,HUB[i][1]+Math.sin(a)*d*.82,HUB[i][2]+(rnd()-.5)*1.1);
 }));
}
const FIXED=X.length;
function buildStrands(){
 X.length=Y.length=Z.length=FIXED;strands=[];seed=4711;
 // Control points sit close to a shared spine, so strands part near the ends and run together between
 const strand=(a,b,kind,from,to,bend,loose)=>{
  const dx=X[b]-X[a],dy=Y[b]-Y[a],n=()=>(rnd()-.5)*loose;
  strands.push({a,b,kind,from,to,s:rnd(),
   c:point(X[a]+dx*.36-dy*bend+n(),Y[a]+dy*.2+dx*bend+n(),Z[a]+n()),d:point(X[b]-dx*.36-dy*bend+n(),Y[b]-dy*.2+dx*bend+n(),Z[b]+n())});
 };
 const some=i=>around[i][rnd()*NEAR|0];
 for(let i=0;i<6;i++)around[i].forEach(n=>strand(n,i,'near',i,i,(rnd()-.5)*.5,.12));
 for(const [q,i] of FEEDS)for(let k=0;k<22;k++)strand(port[q],k%3?some(i):i,'feed',q,i,.05,.42);
 for(const key of new Set(passes.map(p=>p.from+'-'+p.to))){const [f,t]=key.split('-').map(Number);for(let k=0;k<30;k++)strand(k%4?some(f):f,k%3?some(t):t,'pass',f,t,-.17,.34);}
 for(let k=0;k<26;k++)strand(k%3?some(2):2,port[3],'out',2,3,.05,.4);
}
const choice=(role,kind)=>kits[role][kind].from.find(c=>c.id===kits[role][kind].pick);

/* ---------- Camera ---------- */
const HOME={x:.05,y:-.05,z:0,yaw:0,pitch:.1,zoom:1},cam={...HOME};
let W=0,H=0,dragYaw=0,dragPitch=0,zoom=1,quality=1,sx=[],sy=[],sp=[];
function setView(target,dt,clock,pass){
 let goal=HOME;
 if(target>=0){const h=HUB[target];goal={x:W<620?h[0]:h[0]*.86+1.05,y:W<620?h[1]-.9:h[1]*.55,z:h[2],yaw:0,pitch:.08,zoom:W<620?1.5:1.3};}
 // A handoff is framed between its two agents, so the whole line is in view
 if(target>=0&&pass){const a=HUB[pass.from],b=HUB[pass.to],y=(a[1]+b[1])/2;goal={x:(a[0]+b[0])/2,y:W<620?y-.3:y*.8,z:(a[2]+b[2])/2,yaw:0,pitch:.08,zoom:W<620?1.7:1.3};}
 const k=reduced.matches?1:1-Math.exp(-dt*2.2);
 for(const key in HOME)cam[key]+=(goal[key]-cam[key])*k;
 const yaw=cam.yaw+dragYaw+(reduced.matches?0:Math.sin(clock*.2)*.07),pitch=clamp(cam.pitch+dragPitch,-1.1,1.1);
 const c=Math.cos(yaw),s=Math.sin(yaw),cp=Math.cos(pitch),sn=Math.sin(pitch),scale=Math.min(W/12.4,H/6.1)*cam.zoom*zoom;
 for(let i=0;i<X.length;i++){
  const x=X[i]-cam.x,y=Y[i]-cam.y,z=Z[i]-cam.z,u=x*c+z*s,v=z*c-x*s,f=9/Math.max(2,9-(v*cp+y*sn));
  sx[i]=W/2+u*scale*f;sy[i]=H/2+8-(y*cp-v*sn)*scale*f;sp[i]=f;
 }
}

/* ---------- Drawing ---------- */
const halo=[...COLORS,SEAL,ALERT].map(c=>{const s=document.createElement('canvas');s.width=s.height=128;const g=s.getContext('2d'),r=g.createRadialGradient(64,64,0,64,64,64);
 r.addColorStop(0,rgba(c,.5));r.addColorStop(.4,rgba(c,.15));r.addColorStop(1,rgba(c,0));g.fillStyle=r;g.fillRect(0,0,128,128);return s;});
const glow=(i,x,y,r,a)=>{ctx.globalAlpha=a;ctx.drawImage(halo[i],x-r,y-r,r*2,r*2);ctx.globalAlpha=1;};
const seen=(x,y,m=30)=>x>-m&&x<W+m&&y>-m&&y<H+m;
// Logos load from the vendor's own file through the local server; until then, or offline, a neutral icon shows.
const kindIcons=Object.fromEntries(Object.keys(PICKS).map(k=>[k,new Path2D(window.officeIcons.path(k))]));
const logos={};
if(window.officeLogos!==false)for(const id in window.officeToolkits.mcp){const img=new Image();img.onload=()=>{logos[id]=img;shown='';wake();};img.src='./logos/'+id;}
function tile(kind,id,x,y,size,color){
 const logo=kind==='mcp'&&logos[id],r=size/2;
 ctx.beginPath();ctx.roundRect(x-r,y-r,size,size,size*.26);ctx.fillStyle='#fff';ctx.fill();ctx.strokeStyle=logo?LINE:color;ctx.lineWidth=1.25;ctx.stroke();
 if(logo){const box=size*.74,w=logo.naturalWidth||1,h=logo.naturalHeight||1,s=box/Math.max(w,h);ctx.drawImage(logo,x-w*s/2,y-h*s/2,w*s,h*s);return;}
 const s=size/34;ctx.save();ctx.translate(x,y);ctx.scale(s,s);ctx.translate(-12,-12);ctx.strokeStyle=color;ctx.lineWidth=1.9;ctx.lineCap=ctx.lineJoin='round';ctx.stroke(kindIcons[kind]);ctx.restore();
}
const FONT='"Segoe UI Variable Text","Segoe UI",system-ui,sans-serif';
const MUTED='#5b6862',LINE='#d5ddd9';
let hits=[];
function box(x,y,w,h,r,fill,stroke,width=1,shadow=0){
 ctx.beginPath();ctx.roundRect(x,y,w,h,r);
 if(shadow){ctx.shadowColor='rgba(20,35,29,.16)';ctx.shadowBlur=shadow;ctx.shadowOffsetY=shadow*.3;}
 ctx.fillStyle=fill;ctx.fill();ctx.shadowColor='transparent';ctx.shadowBlur=ctx.shadowOffsetY=0;
 if(stroke){ctx.strokeStyle=stroke;ctx.lineWidth=width;ctx.stroke();}
}
function text(value,x,y,font,color,max=Infinity,align='left'){
 ctx.font=font+' '+FONT;ctx.fillStyle=color;ctx.textAlign=align;ctx.textBaseline='middle';
 let shown=value;while(shown.length>3&&ctx.measureText(shown).width>max)shown=shown.replace(/…$/,'').slice(0,-1).trimEnd()+'…';
 ctx.fillText(shown,x,y);
}
function checkmark(x,y,color){ctx.beginPath();ctx.moveTo(x-4,y);ctx.lineTo(x-1,y+3);ctx.lineTo(x+4.5,y-3.5);ctx.strokeStyle=color;ctx.lineWidth=2;ctx.lineCap=ctx.lineJoin='round';ctx.stroke();ctx.lineCap='butt';}
const cube=(a,c,d,b,t)=>{const u=1-t;return u*u*u*a+3*u*u*t*c+3*u*t*t*d+t*t*t*b;};
// Colour and strength of a strand now: [colour, opacity, whether particles run along it]
function strandState(l,time,active,pass,bad,over){
 const spent=over&&bad,ink=[INK,.095,0];
 if(l.kind==='near'){const {share}=stateOf(l.from,time,active);return share||l.from===active?[spent?ALERT:COLORS[l.from],l.from===active?.42:.2,l.from===active?1:0]:ink;}
 if(l.kind==='feed'){const {share}=stateOf(l.to,time,active);return l.to===active?[COLORS[l.to],.3,1]:share?[COLORS[l.to],.13,0]:ink;}
 if(l.kind==='out')return over&&!bad?[COLORS[2],.4,1]:active===2?[COLORS[2],.2,1]:ink;
 const now=pass&&pass.from===l.from&&pass.to===l.to,last=passes.filter(p=>p.from===l.from&&p.to===l.to&&time>=p.end).at(-1);
 if(now)return [bad?ALERT:COLORS[l.from],.4,0];
 return last?[last.type==='review.rejected'?ALERT:COLORS[l.from],.24,0]:ink;
}
/* A handoff in one gesture: the sender's points gather into it, every strand of the pair closes into a single
   line, the line runs to the receiver, and the points open out again around the receiver. */
const part=(p,from,to)=>ease(clamp((p-from)/(to-from)));
let route=null;
function gather(time,pass,bad){
 route=null;if(!pass||time<pass.start)return;
 const still=reduced.matches,p=clamp((time-pass.start)/PASS),{from:f,to:t}=pass,ax=sx[f],ay=sy[f],bx=sx[t],by=sy[t],dx=bx-ax,dy=by-ay;
 const q=[ax,ax+dx*.36-dy*.17,bx-dx*.36-dy*.17,bx,ay,ay+dy*.2+dx*.17,by-dy*.2+dx*.17,by];
 const tight=still?1:part(p,0,.3)*(1-part(p,.76,1));
 route={q,p,f,t,tight,color:bad?ALERT:COLORS[f],tail:still?0:part(p,.74,.96),head:still?1:part(p,.26,.68),still};
 const pull=(n,x,y)=>{sx[n]+=(x-sx[n])*tight;sy[n]+=(y-sy[n])*tight;};
 for(const n of around[f])pull(n,ax,ay);
 for(const l of strands){
  if(l.kind==='near'&&l.from===f){pull(l.c,ax,ay);pull(l.d,ax,ay);}
  else if(l.kind==='pass'&&l.from===f&&l.to===t){pull(l.c,q[1],q[5]);pull(l.d,q[2],q[6]);}
 }
}
const onRoute=(q,t)=>[cube(q[0],q[1],q[2],q[3],t),cube(q[4],q[5],q[6],q[7],t)];
function drawRoute(){
 if(!route)return;
 const {q,p,f,t,color,tail,head,still}=route,small=W<620,wide=small?4.5:6;
 if(head>tail){
  ctx.beginPath();for(let k=0;k<=40;k++)ctx.lineTo(...onRoute(q,tail+(head-tail)*k/40));
  ctx.lineCap=ctx.lineJoin='round';
  for(const [w,c] of [[wide*4,rgba(color,.12)],[wide*2.2,rgba(color,.2)],[wide,color]]){ctx.lineWidth=w;ctx.strokeStyle=c;ctx.stroke();}
 }
 if(still)return;
 // The sender's points ride the line as beads, then settle where the receiver's own points are
 const loose=[];
 ctx.beginPath();
 for(let k=0;k<NEAR;k+=2){
  const late=k/NEAR*.1,go=part(p,.29+late,.71+late),open=part(p,.71+late,.9+late);if(go<=0||open>=1)continue;
  const [x,y]=onRoute(q,go),n=around[t][k];
  if(open>0)loose.push([x+(sx[n]-x)*open,y+(sy[n]-y)*open,1-open*.5]);else{ctx.moveTo(x+wide*.3,y);ctx.arc(x,y,wide*.3,0,TAU);}
 }
 ctx.fillStyle='#fff';ctx.fill();
 for(const [x,y,a] of loose){ctx.beginPath();ctx.arc(x,y,2.8,0,TAU);ctx.fillStyle=rgba(color,a);ctx.fill();}
 if(head>0&&head<1){const [x,y]=onRoute(q,head);ctx.beginPath();ctx.arc(x,y,wide*1.5,0,TAU);ctx.fillStyle=color;ctx.fill();ctx.strokeStyle='#fff';ctx.lineWidth=2.5;ctx.stroke();}
 const hit=part(p,.66,.95);
 if(hit>0&&hit<1){ctx.beginPath();ctx.ellipse(q[3],q[7],small?24+hit*30:70+hit*90,small?24+hit*30:34+hit*70,0,0,TAU);ctx.strokeStyle=rgba(color,.55*(1-hit));ctx.lineWidth=2.5;ctx.stroke();}
}
function web(time,clock,active,pass,bad,over){
 const lines=new Map(),dots=new Map(),into=(map,key,...v)=>{let q=map.get(key);if(!q)map.set(key,q=[]);q.push(...v);};
 for(const l of strands){
  const {a,b,c,d}=l;if(!seen(sx[a],sy[a],200)&&!seen(sx[b],sy[b],200))continue;
  const [color,strength,run]=strandState(l,time,active,pass,bad,over),mine=l.kind==='pass'&&route?.f===l.from&&route.t===l.to;
  // The rest of the web steps back while the line is out
  const quiet=route&&!mine?1-route.tight*.7:1,alpha=Math.round(strength*quiet*50)/50;
  into(lines,rgba(color,alpha),l);
  if(!run||reduced.matches)continue;
  if(route&&route.tight>.4)continue;
  const t=(clock*(.16+l.s*.12)+l.s*7)%1;
  into(dots,rgba(color,Math.ceil(Math.sin(t*Math.PI)*4)/5),cube(sx[a],sx[c],sx[d],sx[b],t),cube(sy[a],sy[c],sy[d],sy[b],t),1.5);
 }
 ctx.lineWidth=.9;
 for(const [color,list] of lines){ctx.beginPath();for(const {a,b,c,d,kind,from,to} of list){const k=kind==='pass'&&route?.f===from&&route.t===to?route.tight:0;ctx.moveTo(sx[a],sy[a]);ctx.bezierCurveTo(sx[c],sy[c],sx[d],sy[d],sx[b]+(sx[to]-sx[b])*k,sy[b]+(sy[to]-sy[b])*k);}ctx.strokeStyle=color;ctx.stroke();}
 for(let i=0;i<6;i++){
  const {share}=stateOf(i,time,active),color=over&&bad?ALERT:COLORS[i];
  for(const on of [false,true]){
   ctx.beginPath();
   around[i].forEach((n,k)=>{if((k/NEAR<share)!==on||!seen(sx[n],sy[n]))return;const q=(k%7?1.7:3)*sp[n];ctx.moveTo(sx[n]+q,sy[n]);ctx.arc(sx[n],sy[n],q,0,TAU);});
   ctx.fillStyle=on?rgba(color,i===active||over?.85:.55):rgba(INK,.24);ctx.fill();
  }
 }
 for(const [color,list] of dots){ctx.beginPath();for(let k=0;k<list.length;k+=3){ctx.moveTo(list[k]+list[k+2],list[k+1]);ctx.arc(list[k],list[k+1],list[k+2],0,TAU);}ctx.fillStyle=color;ctx.fill();}
}
function ports(delivered,area){
 PORTS.forEach(([name],k)=>{
  const n=port[k],x=sx[n],y=sy[n],on=k<3||delivered;if(!seen(x,y,-20)||(area&&x>area.x-60&&x<area.x+area.w+40&&y>area.y-30&&y<area.y+area.h+20))return;
  ctx.beginPath();ctx.arc(x,y,6.5,0,TAU);ctx.fillStyle=on?INK:'#fff';ctx.fill();ctx.strokeStyle=on?INK:'#9aa7a0';ctx.lineWidth=1.5;ctx.stroke();
  ctx.lineJoin='round';ctx.font='600 13px '+FONT;ctx.textAlign='center';ctx.textBaseline='middle';ctx.strokeStyle=PAPER;ctx.lineWidth=4;ctx.strokeText(name,x,y+20);text(name,x,y+20,'600 13px',INK,Infinity,'center');
 });
}
// The working agent's column: candidates while it is choosing, otherwise what it chose and its steps.
function column(role,op,time){
 if(op?.pick&&op.role===role&&focus===null){
  const {from,pick}=kits[role][op.pick],n=from.length,t=clamp((time-op.start)/(op.end-op.start)),win=from.findIndex(f=>f.id===pick),settled=t>.6;
  const at=settled?win:Math.floor(t/.6*(n+win))%n;
  return from.map((f,k)=>({kind:op.pick,id:f.id,label:f.name,on:k===at,done:settled&&k===win,dim:settled&&k!==win}));
 }
 const rows=Object.keys(PICKS).filter(kind=>time>=picked[role]?.[kind]).map(kind=>({kind,id:choice(role,kind).id,label:choice(role,kind).name,done:true}));
 const steps=ops.filter(o=>o.role===role&&!o.pick);
 for(const name of new Set(steps.map(o=>o.label))){
  const mine=steps.filter(o=>o.label===name),now=mine.find(o=>time>=o.start&&time<o.end);
  rows.push({label:SAY[name],on:Boolean(now)&&!passAt(time),done:mine.some(o=>time>=o.end),bad:mine[0].bad&&mine.some(o=>time>=o.start),t:now?(time-now.start)/(now.end-now.start):0});
 }
 return rows;
}
function drawColumn(role,rows,card,small){
 const c=COLORS[role],h=small?30:34,gapY=small?6:8,w=small?Math.min(230,W-40):Math.min(268,W-card.x-card.w-96),total=rows.length*(h+gapY)-gapY;
 const x=small?(W-w)/2:card.x+card.w+72,y0=small?card.y+card.h+26:clamp(card.y+card.h/2-total/2,78,Math.max(78,H-total-16));
 rows.forEach((row,k)=>{
  const y=y0+k*(h+gapY),mid=y+h/2,ax=card.x+card.w,ay=card.y+card.h/2,color=row.bad?ALERT:c;
  ctx.globalAlpha=row.dim?.4:1;
  if(!small){
   ctx.beginPath();ctx.moveTo(ax,ay);ctx.bezierCurveTo(ax+40,ay,x-40,mid,x,mid);ctx.strokeStyle=row.on||row.done?rgba(color,row.on?.9:.4):LINE;ctx.lineWidth=row.on?2:1.25;ctx.stroke();
   if(row.on&&row.t&&!reduced.matches){const t=ease(row.t),u=1-t,bx=u*u*u*ax+3*u*u*t*(ax+40)+3*u*t*t*(x-40)+t*t*t*x,by=u*u*u*ay+3*u*u*t*ay+3*u*t*t*mid+t*t*t*mid;ctx.beginPath();ctx.arc(bx,by,4,0,TAU);ctx.fillStyle=color;ctx.fill();}
  }
  box(x,y,w,h,8,row.on?tint(color):'#fff',row.on?color:row.done?rgba(color,.45):LINE,row.on?1.5:1);
  let left=x+12;
  if(row.kind){tile(row.kind,row.id,x+h/2+1,mid,h-10,row.on||row.done?color:'#9aa7a0');left=x+h+6;}
  else{ctx.beginPath();ctx.arc(x+15,mid,3.5,0,TAU);ctx.fillStyle=row.on||row.done?color:'#c3ccc7';ctx.fill();left=x+27;}
  text(row.label,left,mid+.5,(row.on?'600':'400')+' 13.5px',row.on||row.done?INK:MUTED,x+w-left-(row.done?28:12));
  if(row.done)checkmark(x+w-15,mid,color);
  ctx.globalAlpha=1;
 });
 return {x:x-20,y:y0-8,w:w+28,h:total+16};
}
const tint=hex=>{const v=parseInt(hex.slice(1),16);return `rgb(${[v>>16,v>>8&255,v&255].map(q=>Math.round(255-(255-q)*.1)).join()})`;};
function stateOf(role,time,active){
 const mine=ops.filter(o=>o.role===role),done=mine.filter(o=>time>=o.end).length;
 return {share:mine.length?done/mine.length:0,label:!mine.length?'Không tham gia':done===mine.length?'Đã xong':role===active?'Đang làm':done?'Chờ lượt tiếp':'Chưa bắt đầu'};
}
function cardAt(i,active,time){
 const small=W<620,big=i===active&&!(small&&route),h=big?56:46;
 ctx.font=`600 ${big?15.5:14}px ${FONT}`;
 const logo=time>=picked[i]?.mcp,compact=small&&!big,w=compact?h:Math.max(big?178:150,ctx.measureText(roles[i]).width+h+16+(logo?34:0));
 let x=sx[i]-w/2;if(seen(sx[i],sy[i],-10))x=clamp(x,10,Math.max(10,W-w-10));
 return {i,big,compact,logo,x,y:sy[i]-h/2,w,h};
}
function drawCard(c,time,active){
 const color=COLORS[c.i],{share,label}=stateOf(c.i,time,active),t=c.h-14;
 box(c.x,c.y,c.w,c.h,11,'#fff',c.big?color:LINE,c.big?2:1,c.big?22:9);
 box(c.x+7,c.y+7,t,t,8,share>0||c.i===active?color:'#eef2f0');
 ctx.save();ctx.translate(c.x+7+t/2,c.y+7+t/2);ctx.scale(t/38,t/38);ctx.translate(-12,-12);ctx.strokeStyle=share>0||c.i===active?'#fff':MUTED;ctx.lineWidth=1.9;ctx.lineCap=ctx.lineJoin='round';ctx.stroke(icons[c.i]);ctx.restore();
 if(!c.compact){
  const left=c.x+t+17;
  text(roles[c.i],left,c.y+c.h/2-(c.big?8:7),`600 ${c.big?15.5:14}px`,INK);
  text(label,left,c.y+c.h/2+(c.big?11:10),'400 12.5px',c.big?color:MUTED);
  if(c.logo)tile('mcp',kits[c.i].server,c.x+c.w-21,c.y+c.h/2,26,LINE);
 }
 if(c.big&&share>0){ctx.save();ctx.beginPath();ctx.roundRect(c.x+1,c.y+1,c.w-2,c.h-2,10);ctx.clip();ctx.fillStyle=color;ctx.fillRect(c.x,c.y+c.h-4,c.w*share,4);ctx.restore();}
 ctx.globalAlpha=1;
}
function draw(time,clock,active){
 const dpr=Math.min(devicePixelRatio||1,2)*quality;ctx.setTransform(dpr,0,0,dpr,0,0);
 const pass=passAt(time),op=opAt(time),over=time>=end,small=W<620;
 const bad=pass?.type==='review.rejected'||pass?.type==='human.required'||(over&&scenario.value==='reject');
 ctx.fillStyle=PAPER;ctx.fillRect(0,0,W,H);
 if(active>=0)glow(active,sx[active],sy[active],300,.42);
 gather(time,pass,bad);
 web(time,clock,active,pass,bad,over);
 drawRoute();
 // Quiet corners behind the captions
 for(const [x,y,rx,ry] of small?[[0,0,300,130],[W,H,330,90]]:[[0,0,400,150],[W,0,380,110]]){
  ctx.save();ctx.translate(x,y);ctx.scale(rx,ry);const g=ctx.createRadialGradient(0,0,0,0,0,1);g.addColorStop(0,'rgba(252,253,252,.97)');g.addColorStop(.65,'rgba(252,253,252,.88)');g.addColorStop(1,'rgba(252,253,252,0)');ctx.fillStyle=g;ctx.fillRect(-1,-1,2,2);ctx.restore();
 }
 const cards=FLOW.map(i=>cardAt(i,active,time)),main=cards.find(c=>c.i===active);
 let rows=main&&(focus!==null||!pass)?column(active,op,time):[];
 if(small&&rows.length>4){const at=rows.findIndex(q=>q.on);rows=rows.slice(clamp((at<0?rows.length:at+1)-4,0,rows.length-4)).slice(0,4);}
 // The column's place is needed first, so cards behind it can step back
 const area=rows.length?(small?{x:0,y:main.y+main.h+10,w:W,h:rows.length*36+24}:{x:main.x+main.w+20,y:0,w:Math.min(268,W-main.x-main.w-96)+70,h:H}):null;
 const meets=(c,q)=>c.x<q.x+q.w&&c.x+c.w>q.x&&c.y<q.y+q.h&&c.y+c.h>q.y,caption={x:0,y:0,w:Math.min(W*.6,330),h:small?84:100};
 // Cards that would sit under the column or the caption, or are half out of view, are left out
 const clear=c=>seen(sx[c.i],sy[c.i],-10)&&c.y>8&&c.y+c.h<H-8&&!meets(c,caption)&&!(area&&meets(c,area));
 for(const c of cards)if(c!==main&&clear(c))drawCard(c,time,active);
 ports(over&&!bad,area);
 if(rows.length){if(!small){const w=area.w+60,g=ctx.createLinearGradient(area.x,0,area.x+w,0);for(const [at,a] of [[0,0],[.2,.78],[.75,.78],[1,0]])g.addColorStop(at,`rgba(252,253,252,${a})`);ctx.fillStyle=g;ctx.fillRect(area.x,0,w,H);}drawColumn(active,rows,main,small);}
 if(main)drawCard(main,time,active);
 hits=cards.filter(c=>c===main||clear(c));
}

/* ---------- Panels ---------- */
const hand=by('net-hand'),hctx=hand.getContext('2d');
const nextPass=time=>passes.find(p=>time<p.end)??passes.at(-1);
const span=k=>[k?passes[k-1].end:INTRO,passes[k]?.end??end];
function drawHand(time,clock){
 const w=hand.clientWidth,h=hand.clientHeight,d=Math.min(devicePixelRatio||1,2),p=nextPass(time);if(!w||!p)return;
 if(hand.width!==Math.round(w*d)||hand.height!==Math.round(h*d)){hand.width=Math.round(w*d);hand.height=Math.round(h*d);}
 const c=hctx,x0=24,x1=w-24,y=h/2,q=(a,b,e,t)=>(1-t)*(1-t)*a+2*(1-t)*t*b+t*t*e;c.setTransform(d,0,0,d,0,0);c.clearRect(0,0,w,h);
 for(let k=-2;k<=2;k++){
  const cy=y+k*h*.4;c.beginPath();c.moveTo(x0,y);c.quadraticCurveTo(w/2,cy,x1,y);c.strokeStyle=rgba(INK,.16);c.lineWidth=1;c.stroke();
  for(let m=0;m<5;m++){const t=reduced.matches?(m+.5)/5:(clock*.24+m/5+(k+2)*.07)%1;c.beginPath();c.arc(q(x0,w/2,x1,t),q(y,cy,y,t),2,0,TAU);c.fillStyle=COLORS[t<.5?p.from:p.to];c.fill();}
 }
 for(const [i,x] of [[p.from,x0],[p.to,x1]]){
  c.beginPath();c.arc(x,y,18,0,TAU);c.fillStyle='#fff';c.fill();c.beginPath();c.arc(x,y,16,0,TAU);c.fillStyle=COLORS[i];c.fill();
  c.save();c.translate(x,y);c.scale(.78,.78);c.translate(-12,-12);c.strokeStyle='#fff';c.lineWidth=2;c.lineCap=c.lineJoin='round';c.stroke(icons[i]);c.restore();
 }
}
function progress(time){
 const share=clamp((time-INTRO)/(end-INTRO));by('net-percent').textContent=Math.round(share*100)+'%';
 by('net-ring').querySelectorAll('line').forEach((l,k)=>{l.style.opacity=k<share*48?1:.16;});
 by('net-track').querySelectorAll('i').forEach((b,k)=>{const [a,z]=span(k);b.style.transform=`scaleX(${clamp((time-a)/(z-a))})`;});
}
function panels(time,who){
 const op=opAt(time),at=ops.indexOf(op),pass=passAt(time),over=time>=end,p=nextPass(time),text=(tag,value,cls)=>{const e=document.createElement(tag);e.textContent=value;if(cls)e.className=cls;return e;};
 by('net-count').textContent=(at+1)+'/'+ops.length;
 by('net-log').replaceChildren(...(at<0?[text('li','Chưa có sự kiện.','none')]:ops.slice(Math.max(0,at-4),at+1).map((o,k,a)=>{
  const n=at-a.length+2+k,live=n===at+1&&!pass&&!over,row=document.createElement('li');row.style.setProperty('--c',COLORS[o.role]);
  if(live)row.className='live';else if(o.bad)row.className='alert';
  const done=!o.pick||time>=picked[o.role][o.pick];
  row.append(text('span','#'+n),text('span',o.pick?'Chọn '+(o.pick==='skill'?'kỹ năng':o.label)+(done?': '+choice(o.role,o.pick).name:''):SAY[o.label]),text('span',live?'Đang chạy':o.label==='human.required'?'Chờ người':o.bad?'Trả lại':'Xong'));return row;}).reverse()));
 for(const row of by('net-bars').children){const i=+row.dataset.role,n=ops.filter((o,k)=>k<=at&&o.role===i).length;row.classList.toggle('on',i===who);row.querySelectorAll('i').forEach((b,k)=>b.classList.toggle('on',k<n));row.lastChild.textContent=n;}
 by('net-hand-state').textContent=time>=passes.at(-1).end?'Đã xong':pass?'Đang chuyển':'Kế tiếp';
 by('net-hand-text').textContent=roles[p.from]+' → '+roles[p.to];
 by('net-step').textContent=over?'Hoàn tất':'Bước '+(passes.filter(x=>time>=x.end).length+1)+'/'+(passes.length+1);
}
function buildPanels(){
 const steps=[...passes.map(p=>p.from),3];
 by('net-bars').innerHTML=FLOW.map(i=>`<div data-role="${i}" style="--c:${COLORS[i]}"><span></span><b>${'<i></i>'.repeat(ops.filter(o=>o.role===i).length)}</b><em>0</em></div>`).join('');
 for(const r of by('net-bars').children)r.firstChild.textContent=r.firstChild.title=roles[+r.dataset.role];
 by('net-track').innerHTML=steps.map(i=>`<b style="--c:${COLORS[i]}"><i></i></b>`).join('');
 by('net-ring').innerHTML=Array.from({length:48},(_,k)=>{const a=k/48*TAU-TAU/4,c=Math.cos(a),s=Math.sin(a),t=INTRO+(k+.5)/48*(end-INTRO),i=steps[steps.findIndex((_,n)=>t<span(n)[1])]??3;return `<line x1="${40+c*27}" y1="${40+s*27}" x2="${40+c*36}" y2="${40+s*36}" stroke="${COLORS[i]}"/>`;}).join('');
}

/* ---------- Caption and timeline ---------- */
let focus=null,shown='',seeking=false;
function caption(time){
 const op=opAt(time),pass=passAt(time),over=time>=end,waiting=over&&scenario.value==='reject';
 const formed=Math.round(formedAt(time)*100);
 by('net-formed').textContent=waiting?'Chờ người quyết định':formed===100?'Đã bàn giao':'Độ hoàn thiện '+formed+'%';
 lanes.style.setProperty('--t',time/total);if(!seeking)seek.value=time/total*1000;
 drawHand(time,clock);progress(time);
 const key=[ops.indexOf(op),!!pass,over,focus,op?.pick&&time>=picked[op.role][op.pick]].join();if(key===shown)return;shown=key;
 const who=focus??(over||!op?-1:op.role),policy=focus===null?null:window.officePolicies[squad.value][focus];
 by('net-role').textContent=who<0?(over?'Kết thúc':'Chuẩn bị'):roles[who];
 by('net-role').style.color=who<0?SEAL:COLORS[who];
 by('net-action').textContent=policy?policy.specialty:over?(waiting?'Cần người quyết định':'Sản phẩm đã bàn giao'):!op?'Yêu cầu vừa đến':op.pick?'Chọn '+(op.pick==='skill'?'kỹ năng':op.label):SAY[op.label];
 by('net-detail').textContent=policy?policy.output:over?(waiting?'Bản nháp bị trả lại 3 lần nên quy trình dừng.':'Nhật ký đã được đối chiếu.'):!op?'Chưa có gì được tạo.':pass?'Chuyển sang '+roles[pass.to]:!op.pick?'Bước '+(ops.indexOf(op)+1)+' trong '+ops.length:time>=picked[op.role][op.pick]?choice(op.role,op.pick).name:'Đang so các lựa chọn';
 panels(time,who);
 seek.setAttribute('aria-valuetext',by('net-role').textContent+': '+by('net-action').textContent);
 lanes.querySelectorAll('.net-lane').forEach(l=>{const i=+l.dataset.role;l.classList.toggle('on',i===who);l.firstChild.setAttribute('aria-pressed',focus===i);});
}
function setup(){
 buildTimeline();buildStrands();buildPanels();shown='';by('net-product').textContent='Sản phẩm: '+profiles[squad.value][1];
 const pc=t=>(t/total*100).toFixed(3);
 lanes.innerHTML=FLOW.map(i=>`<div class="net-lane" data-role="${i}" style="--c:${COLORS[i]}"><button type="button"><svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${GLYPHS[i]}"/></svg><span></span></button><div>${ops.filter(o=>o.role===i).map(o=>`<i class="${o.event?'event':o.pick?'pick':''}${o.bad?' bad':''}" title="${o.pick?'Chọn '+o.label:SAY[o.label]}" style="left:${pc(o.start)}%;width:calc(${pc(o.end-o.start)}% - 2px)"></i>`).join('')}</div></div>`).join('')
 +`<div class="net-over"><svg viewBox="0 0 100 6" preserveAspectRatio="none" aria-hidden="true">${passes.map(p=>{const a=FLOW.indexOf(p.from)+.5,b=FLOW.indexOf(p.to)+.5,x0=pc(p.start),x1=pc(p.end),m=(+x0+ +x1)/2;return `<path class="${p.type==='review.rejected'||p.type==='human.required'?'bad':''}" d="M${x0} ${a}C${m} ${a} ${m} ${b} ${x1} ${b}"/>`;}).join('')}</svg><b></b></div>`;
 lanes.querySelectorAll('.net-lane').forEach(l=>{const i=+l.dataset.role;l.querySelector('span').textContent=roles[i];l.firstChild.title=roles[i];l.firstChild.onclick=()=>{focus=focus===i?null:i;dragYaw=dragPitch=0;wake();};
  l.lastChild.onclick=e=>{const r=l.lastChild.getBoundingClientRect();jump((e.clientX-r.left)/r.width*total);};});
}

/* ---------- Loop ---------- */
let time=0,clock=0,playing=false,last=0,frame=0,visible=false,started=false,slow=0;
const label=()=>{play.textContent=playing?'Tạm dừng':time>=total?'Phát lại':time>0?'Tiếp tục':'Phát';};
function jump(t){time=clamp(t,0,total);focus=null;label();wake();}
function tick(now){
 frame=0;if(!visible||document.hidden){last=0;return;}
 const raw=last?(now-last)/1000:0,dt=Math.min(.05,raw);last=now;if(!reduced.matches)clock+=dt;
 if(playing&&!seeking){time=Math.min(total,time+dt*+speed.value);if(time>=total){playing=false;label();}}
 // Lower the canvas resolution on slow machines instead of dropping frames
 slow=raw>.03?slow+1:Math.max(0,slow-1);if(slow>30&&quality>.5){quality-=.25;slow=0;resize();}
 const op=opAt(time),pass=passAt(time),active=focus??(time>=end||!op?-1:pass&&time>pass.start+PASS*.5?pass.to:op.role);
 setView(active,dt,clock,focus===null?passAt(time):null);draw(time,clock,active);caption(time);
 if(!reduced.matches||playing)frame=requestAnimationFrame(tick);else last=0;
}
function wake(){if(!frame&&visible&&!document.hidden)frame=requestAnimationFrame(tick);}
function resize(){W=canvas.clientWidth;H=canvas.clientHeight;const d=Math.min(devicePixelRatio||1,2)*quality;canvas.width=Math.round(W*d);canvas.height=Math.round(H*d);}
new ResizeObserver(()=>{resize();wake();}).observe(canvas);
new IntersectionObserver(([e])=>{visible=e.isIntersecting&&canvas.clientWidth>0;if(visible&&!started){started=true;playing=!reduced.matches;label();}wake();}).observe(host);
document.addEventListener('visibilitychange',wake);reduced.addEventListener('change',wake);
play.onclick=()=>{if(time>=total)time=0;focus=null;playing=!playing;label();wake();};
seek.oninput=()=>jump(seek.value/1000*total);
seek.onpointerdown=()=>{seeking=true;};
for(const type of ['pointerup','pointercancel'])addEventListener(type,()=>{seeking=false;});
squad.onchange=scenario.onchange=()=>{time=0;focus=null;playing=!reduced.matches;setup();label();wake();};
let drag=null;
canvas.onpointerdown=e=>{if(e.button)return;drag={x:e.clientX,y:e.clientY,yaw:dragYaw,pitch:dragPitch};canvas.setPointerCapture(e.pointerId);};
canvas.onpointermove=e=>{if(!drag)return;dragYaw=drag.yaw+(e.clientX-drag.x)*.007;dragPitch=clamp(drag.pitch+(e.clientY-drag.y)*.005,-.32,.75);wake();};
canvas.onpointerup=e=>{if(!drag)return;
 if(Math.hypot(e.clientX-drag.x,e.clientY-drag.y)<5){const r=canvas.getBoundingClientRect(),x=e.clientX-r.left,y=e.clientY-r.top,hit=hits.findLast(t=>x>t.x&&x<t.x+t.w&&y>t.y&&y<t.y+t.h);focus=hit&&hit.i!==focus?hit.i:null;dragYaw=dragPitch=0;}
 drag=null;wake();};
canvas.onpointercancel=()=>{drag=null;};
canvas.addEventListener('wheel',e=>{e.preventDefault();zoom=clamp(zoom*Math.exp(-e.deltaY*.001),.7,1.9);wake();},{passive:false});
const current=window.officeActiveAgent;if(current&&profiles[current.squad])squad.value=current.squad;
setup();label();
})();
