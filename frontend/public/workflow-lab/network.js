(() => {
'use strict';
// Agent network: replays an ai-office/2 scenario on a 3D mesh. Agents are hubs in the mesh, their
// signals spread edge by edge, and a handoff walks the shortest path between two hubs.
// The mesh is woven as the deliverable takes shape and tears when a review rejects it.
// Every state is a function of the replay time, so the timeline can be scrubbed both ways.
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
// How much of the mesh is woven when a status is reached.
const FORMED={SCOPING:.15,READY:.38,WORKING:.4,IN_REVIEW:.8,CHANGES_REQUESTED:.46,APPROVED:.9,DELIVERING:.92,DELIVERED:1,WAITING_FOR_HUMAN:.46};
const host=document.getElementById('network');
host.innerHTML=`<div class="net-head"><div><h1>Mạng agent</h1><p>Phát lại quy trình mô phỏng, không phải phiên chạy thật.</p></div>
<div class="net-controls"><label>Đội <select id="net-squad"></select></label><label>Kịch bản <select id="net-scenario"><option value="approve">Duyệt, rồi bàn giao</option><option value="reject">Trả lại 3 lần, chờ người</option></select></label><label>Tốc độ <select id="net-speed"><option value=".5">0,5×</option><option value="1" selected>1×</option><option value="2">2×</option></select></label><button type="button" class="primary" id="net-play">Phát</button></div></div>
<div class="net-stage"><canvas id="net-canvas" role="img" aria-label="Mạng lưới 3D nối sáu agent, công cụ và luồng bàn giao"></canvas>
<div class="net-now"><span id="net-role"></span><strong id="net-action"></strong><p id="net-detail"></p></div>
<dl class="net-kit" id="net-kit"></dl><div class="net-product"><span id="net-product"></span><strong id="net-formed"></strong></div></div>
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
const INTRO=1.6,PASS=1.1,OUTRO=2.2,PICK=.95;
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

/* ---------- Mesh ---------- */
const HUB=[[-.15,.3,.75],[1.75,-1.35,.35],[3.75,.15,-.1],[1.95,1.65,-.55],[-3.7,.55,.1],[-2.05,-1.25,.35]];
const COUNT=560;
let seed=1;const rnd=()=>(seed=seed*16807%2147483647)/2147483647;
const X=[],Y=[],Z=[],edges=[],near=[];           // vertices 0-5 are the hubs
const reach=[],back=[];                          // per hub: distance to, and previous vertex on the way to, each vertex
let owner=[],weave=[],leaves=[];
const gap=(a,b)=>Math.hypot(X[a]-X[b],Y[a]-Y[b],Z[a]-Z[b]);
(function buildMesh(){
 seed=4321;
 const add=(x,y,z)=>X.push(x)&&Y.push(y)&&Z.push(z)-1;
 HUB.forEach(h=>add(...h));
 // Best of several candidates keeps the mesh even, with denser patches around the hubs.
 while(X.length<COUNT){
  let best=null,far=-1;
  for(let k=0;k<7;k++){
   const a=rnd()*TAU,r=Math.sqrt(rnd()),p=[Math.cos(a)*r*5.1,Math.sin(a)*r*2.65,(rnd()-.5)*3*Math.sqrt(1-r*r*.8)];
   let d=9,h=9;
   for(let j=0;j<X.length;j++){const g=Math.hypot(p[0]-X[j],p[1]-Y[j],p[2]-Z[j]);d=Math.min(d,g);if(j<6)h=Math.min(h,g);}
   const score=d*(1+.9*Math.exp(-h*1.3));if(score>far){far=score;best=p;}
  }
  add(...best);
 }
 const links=X.map(()=>new Map());
 const join=(a,b)=>{if(a===b||links[a].has(b))return;const d=gap(a,b);links[a].set(b,d);links[b].set(a,d);edges.push([a,b]);};
 X.forEach((_,i)=>X.map((_,j)=>j).filter(j=>j!==i&&(i<6||j>5)).sort((a,b)=>gap(i,a)-gap(i,b)).slice(0,i<6?13:3).forEach(j=>join(i,j)));
 const walk=from=>{
  const dist=X.map(()=>Infinity),prev=X.map(()=>-1),open=new Set([from]);dist[from]=0;
  while(open.size){let n=-1;for(const v of open)if(n<0||dist[v]<dist[n])n=v;open.delete(n);
   for(const [m,d] of links[n])if(dist[n]+d<dist[m]){dist[m]=dist[n]+d;prev[m]=n;open.add(m);}}
  return [dist,prev];
 };
 // Tie any separate island to the main mesh
 for(;;){const [dist]=walk(0),out=dist.findIndex(d=>d===Infinity);if(out<0)break;
  let to=0;dist.forEach((d,j)=>{if(d<Infinity&&gap(out,j)<gap(out,to))to=j;});join(out,to);}
 for(let i=0;i<6;i++)[reach[i],back[i]]=walk(i);
 owner=X.map((_,n)=>{let o=0;for(let i=1;i<6;i++)if(reach[i][n]<reach[o][n])o=i;return o;});
 // The mesh is woven outward from the intake hub
 const rank=X.map((_,n)=>n).sort((a,b)=>reach[4][a]-reach[4][b]);rank.forEach((n,k)=>{weave[n]=k/(X.length-1);});
 edges.forEach(e=>e.push(Math.max(weave[e[0]],weave[e[1]]),rnd()));
})();
const MESH=X.length;
function route(from,to){const list=[to];while(list.at(-1)!==from)list.push(back[from][list.at(-1)]);return list.reverse();}
const choice=(role,kind)=>kits[role][kind].from.find(c=>c.id===kits[role][kind].pick);
function buildLeaves(){
 X.length=Y.length=Z.length=MESH;leaves=[];
 for(let i=0;i<6;i++){
  const other=[...new Set([...TOOLS[i],...window.officePolicies[squad.value][i].events])].slice(0,5).map(n=>['',n]);
  // Chosen items sit apart from each other, with the plain tools between them
  const names=[['skill',choice(i,'skill').name],...other.splice(0,1),['mcp',kits[i].tool],...other.splice(0,1),['plugin',choice(i,'plugin').name],...other];
  names.forEach(([kind,name],k)=>{
   // Fan out on the side that has room, away from the centre of the mesh
   const side=HUB[i][0]<-1?-1:1,a=(names.length>1?k/(names.length-1)-.5:0)*2.35,r=1.12+(k%2)*.2;
   X.push(HUB[i][0]+side*Math.cos(a)*r);Y.push(HUB[i][1]+Math.sin(a)*r*.95);Z.push(HUB[i][2]+.45);
   leaves.push({n:X.length-1,i,name,side,kind});
  });
 }
}

/* ---------- Camera ---------- */
const HOME={x:.05,y:.12,z:0,yaw:0,pitch:.1,zoom:1},cam={...HOME};
let W=0,H=0,dragYaw=0,dragPitch=0,zoom=1,quality=1,sx=[],sy=[],sp=[];
function setView(target,dt,clock){
 let goal=HOME;
 if(target>=0){const h=HUB[target];goal={x:h[0]*.88+(h[0]<-1?-.25:.3),y:h[1]*.82+.1,z:h[2],yaw:-h[0]*.075,pitch:.1+h[1]*.05,zoom:W<620?1.7:1.72};}
 const k=reduced.matches?1:1-Math.exp(-dt*2.2);
 for(const key in HOME)cam[key]+=(goal[key]-cam[key])*k;
 const yaw=cam.yaw+dragYaw+(reduced.matches?0:Math.sin(clock*.21)*.11),pitch=clamp(cam.pitch+dragPitch,-1.1,1.1);
 const c=Math.cos(yaw),s=Math.sin(yaw),cp=Math.cos(pitch),sn=Math.sin(pitch),scale=Math.min(W/11.4,H/6.3)*cam.zoom*zoom;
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
const MONO='ui-monospace,SFMono-Regular,Menlo,Consolas,monospace';
function hexagon(x,y,r){ctx.beginPath();for(let k=0;k<6;k++){const a=k*TAU/6+TAU/12;ctx.lineTo(x+Math.cos(a)*r,y+Math.sin(a)*r);}ctx.closePath();}
// Logos load from the vendor's own file through the local server; until then, or offline, a neutral icon shows.
const kindIcons=Object.fromEntries(Object.keys(PICKS).map(k=>[k,new Path2D(window.officeIcons.path(k))]));
const logos={};
if(window.officeLogos!==false)for(const id in window.officeToolkits.mcp){const img=new Image();img.onload=()=>{logos[id]=img;shown='';wake();};img.src='./logos/'+id;}
function tile(kind,id,x,y,size,color){
 const logo=kind==='mcp'&&logos[id],r=size/2;
 ctx.beginPath();ctx.roundRect(x-r,y-r,size,size,size*.26);ctx.fillStyle='#fff';ctx.fill();ctx.strokeStyle=color;ctx.lineWidth=1.5;ctx.stroke();
 if(logo){const box=size*.74,w=logo.naturalWidth||1,h=logo.naturalHeight||1,s=box/Math.max(w,h);ctx.drawImage(logo,x-w*s/2,y-h*s/2,w*s,h*s);return;}
 const s=size/34;ctx.save();ctx.translate(x,y);ctx.scale(s,s);ctx.translate(-12,-12);ctx.strokeStyle=color;ctx.lineWidth=1.9;ctx.lineCap=ctx.lineJoin='round';ctx.stroke(kindIcons[kind]);ctx.restore();
}
// Candidates circle the agent; the highlight passes over them and settles on the one that fits.
function choosing(op,time){
 const {role,pick}=op,{from,pick:best}=kits[role][pick],n=from.length,t=clamp((time-op.start)/(op.end-op.start)),c=COLORS[role];
 const win=from.findIndex(f=>f.id===best),settled=t>.6,at=settled?win:Math.floor(t/.6*(n+win))%n,R=Math.min(W*.33,H*.31,175),grow=ease(clamp(t/.15)),out=ease(clamp((t-.88)/.12));
 ctx.fillStyle=`rgba(252,253,252,${.74*grow*(1-out)})`;ctx.fillRect(0,0,W,H);
 from.forEach((f,k)=>{
  const a=-Math.PI/2+k/n*TAU,r=R*grow*(k===win?1-out:1),x=sx[role]+Math.cos(a)*r*1.2,y=sy[role]+Math.sin(a)*r*.88,on=k===at;
  ctx.globalAlpha=(settled&&k!==win?.28:1)*grow*(k===win?1-out*.6:1-out);
  ctx.beginPath();ctx.moveTo(sx[role],sy[role]);ctx.lineTo(x,y);ctx.strokeStyle=on?(settled?SEAL:c):rgba(c,.3);ctx.lineWidth=on?2.4:1;ctx.stroke();
  tile(pick,f.id,x,y,on?48:38,on?(settled?SEAL:c):rgba(c,.6));
  ctx.font=`${on?700:500} ${W<620?11:13}px system-ui,sans-serif`;ctx.textAlign='center';ctx.textBaseline='middle';
  let label=f.name;const max=W<620?96:190;while(label.length>4&&ctx.measureText(label).width>max)label=label.slice(0,-2).trimEnd()+'…';
  const half=ctx.measureText(label).width/2+6,lx=clamp(x,half,W-half);
  ctx.lineWidth=4;ctx.lineJoin='round';ctx.strokeStyle=PAPER;ctx.strokeText(label,lx,y+36);ctx.fillStyle=on?(settled?SEAL:c):'#4d5f56';ctx.fillText(label,lx,y+36);
  if(settled&&k===win){ctx.beginPath();ctx.arc(x+21,y-21,9,0,TAU);ctx.fillStyle=SEAL;ctx.fill();ctx.beginPath();ctx.moveTo(x+17,y-21);ctx.lineTo(x+20,y-18);ctx.lineTo(x+25.5,y-24);ctx.strokeStyle='#fff';ctx.lineWidth=2.2;ctx.stroke();}
 });
 ctx.globalAlpha=1;
}
let hits=[];
function draw(time,clock,active){
 const dpr=Math.min(devicePixelRatio||1,2)*quality;ctx.setTransform(dpr,0,0,dpr,0,0);
 const pass=passAt(time),op=opAt(time),formed=formedAt(time),over=time>=end;
 const bad=pass?.type==='review.rejected'||pass?.type==='human.required'||(over&&scenario.value==='reject');
 const lit=focus??(over||!op?-1:op.role),reading=lit===1||lit===3;
 ctx.fillStyle=PAPER;ctx.fillRect(0,0,W,H);
 // A soft band in the working agent's colour drifts down the page
 if(!reduced.matches){const y=((clock*.05)%1.3-.15)*H,c=COLORS[lit<0?0:lit],g=ctx.createLinearGradient(0,y-120,0,y);g.addColorStop(0,rgba(c,0));g.addColorStop(1,rgba(c,.07));ctx.fillStyle=g;ctx.fillRect(0,y-120,W,120);ctx.fillStyle=rgba(c,.18);ctx.fillRect(0,y,W,1);}
 for(let i=0;i<6;i++)glow(i,sx[i],sy[i],(i===lit?210:120)*sp[i]*Math.sqrt(cam.zoom*zoom),i===lit?.8:.3);
 if(over&&bad)glow(7,W/2,H/2,Math.max(W,H)*.6,.35);
 // Edges, batched by colour. Signals leave a working hub, and run toward one that is reading.
 const batches=new Map(),put=(color,width,a,b,c,d)=>{const key=color+width;let l=batches.get(key);if(!l)batches.set(key,l={color,width,p:[]});l.p.push(a,b,c,d);};
 for(const [a,b,at] of edges){
  if(!seen(sx[a],sy[a])&&!seen(sx[b],sy[b]))continue;
  const woven=formed>=at,depth=sp[a]+sp[b]>1.97;
  const torn=bad&&pass&&!woven&&at<pass.was+.02;
  put(torn?rgba(ALERT,.75*(1-clamp((time-pass.start)/PASS))+.1):woven?rgba(over&&bad?ALERT:COLORS[owner[a]],depth?.46:.26):depth?'rgba(20,35,29,.15)':'rgba(20,35,29,.08)',woven?1.1:.8,sx[a],sy[a],sx[b],sy[b]);
  if(lit<0||(pass&&focus===null))continue;
  const D=reach[lit],fade=Math.exp(-Math.min(D[a],D[b])*.62);if(fade<.06)continue;
  put(rgba(COLORS[lit],Math.ceil(fade*5)/6),1.2,sx[a],sy[a],sx[b],sy[b]);
  if(reduced.matches)continue;
  // The bright part of a wave passes along the edge from its near end to its far end
  const n=D[a]<D[b]?a:b,f=n===a?b:a,wave=.85,span=Math.max(.01,D[f]-D[n]);
  const head=((clock*1.15-(reading?-1:1)*D[n])%wave+wave)%wave,t=(reading?wave-head:head)/span;
  if(t>=0&&t<=1){const t0=clamp(t-(reading?-1:1)*.45);put(rgba(COLORS[lit],1),2.4,mix(sx[n],sx[f],t0),mix(sy[n],sy[f],t0),mix(sx[n],sx[f],t),mix(sy[n],sy[f],t));}
 }
 for(const {color,width,p} of batches.values()){ctx.beginPath();for(let j=0;j<p.length;j+=4){ctx.moveTo(p[j],p[j+1]);ctx.lineTo(p[j+2],p[j+3]);}ctx.strokeStyle=color;ctx.lineWidth=width;ctx.stroke();}
 // Vertices
 for(let i=0;i<6;i++)for(const on of [false,true]){
  ctx.beginPath();
  for(let n=6;n<MESH;n++){if(owner[n]!==i||(formed>=weave[n])!==on||!seen(sx[n],sy[n]))continue;const r=(on?2:1.3)*sp[n]*(n%9?1:1.9);ctx.moveTo(sx[n]+r,sy[n]);ctx.arc(sx[n],sy[n],r,0,TAU);}
  ctx.fillStyle=on?(over&&bad?ALERT:COLORS[i]):'rgba(20,35,29,.42)';ctx.fill();
 }
 // A handoff walks the shortest path through the mesh
 if(pass){
  const list=route(pass.from,pass.to),c=bad?ALERT:COLORS[pass.from],steps=[0];
  for(let k=1;k<list.length;k++)steps.push(steps[k-1]+gap(list[k-1],list[k]));
  const all=steps.at(-1),done=ease((time-pass.start)/PASS)*all;let x=sx[pass.from],y=sy[pass.from];
  ctx.lineCap=ctx.lineJoin='round';
  for(const [w,a] of [[11,.16],[5,.4],[2.2,1]]){
   ctx.beginPath();ctx.moveTo(sx[list[0]],sy[list[0]]);
   for(let k=1;k<list.length;k++){const t=clamp((done-steps[k-1])/(steps[k]-steps[k-1]));if(t<=0)break;x=mix(sx[list[k-1]],sx[list[k]],t);y=mix(sy[list[k-1]],sy[list[k]],t);ctx.lineTo(x,y);}
   ctx.strokeStyle=rgba(c,a);ctx.lineWidth=w;ctx.stroke();
  }
  ctx.lineCap='butt';
  list.forEach((n,k)=>{if(steps[k]<=done){ctx.beginPath();ctx.arc(sx[n],sy[n],3.4,0,TAU);ctx.fillStyle=c;ctx.fill();}});
  glow(bad?7:pass.from,x,y,44,1);ctx.beginPath();ctx.arc(x,y,6.5,0,TAU);ctx.fillStyle='#fff';ctx.fill();ctx.strokeStyle=c;ctx.lineWidth=3;ctx.stroke();
 }
 // Quiet corners behind the captions
 for(const [x,y,rx,ry] of W<620?[[0,0,300,130],[W,H,330,90]]:[[0,0,400,170],[W,0,380,110]]){
  ctx.save();ctx.translate(x,y);ctx.scale(rx,ry);const g=ctx.createRadialGradient(0,0,0,0,0,1);g.addColorStop(0,'rgba(252,253,252,.97)');g.addColorStop(.65,'rgba(252,253,252,.88)');g.addColorStop(1,'rgba(252,253,252,0)');ctx.fillStyle=g;ctx.fillRect(-1,-1,2,2);ctx.restore();
 }
 // Names reserve their space first; tool labels take what is left
 const boxes=[[0,0,Math.min(W*.6,330),104],[W-250,0,250,66]];hits=[];
 if(W>=620&&lit>=0)boxes.push([0,H-142,360,142]);
 const free=(x,y,w,h)=>!boxes.some(b=>x<b[0]+b[2]&&x+w>b[0]&&y<b[1]+b[3]&&y+h>b[1]);
 for(const i of [...FLOW].sort((a,b)=>(b===active)-(a===active))){
  if(!seen(sx[i],sy[i],0))continue;
  const big=i===active,size=big?17:13.5,r=(big?23:16)*clamp(sp[i],.85,1.2);
  ctx.font=`${big?700:600} ${size}px system-ui,sans-serif`;
  const w=ctx.measureText(roles[i]).width+(big?26:18);
  const tx=clamp(sx[i],w/2+8,Math.max(w/2+8,W-w/2-8)),named=big||free(tx-w/2,sy[i]+r+3,w,size+12);
  hits.push({i,big,size,r,w,named,x:tx,y:sy[i]+r+size*1.15});
  if(!named)continue;
  boxes.push([sx[i]-r-3,sy[i]-r-14,r*2+36,r*2+17],[tx-w/2-4,sy[i]+r,w+8,size+22]);
 }
 const picking=focus===null&&op?.pick&&!pass&&!over;
 ctx.textBaseline='middle';
 for(const l of picking?[]:[...leaves].sort((a,b)=>(b.i===lit)-(a.i===lit)||!!b.kind-!!a.kind)){
  const mine=l.i===lit,x=sx[l.n],y=sy[l.n],c=COLORS[l.i];
  if(!seen(x,y,0)||(!mine&&(W<900||l.kind))||(l.kind&&!(time>=picked[l.i]?.[l.kind])))continue;
  const now=mine&&op&&!over&&!pass&&op.role===l.i&&op.label===l.name;
  ctx.font=`${now?700:mine?600:400} ${mine?12.5:11}px ${MONO}`;
  const pad=l.kind?19:9,w=ctx.measureText(l.name).width,left=l.side<0?x-w>10:x+w+14>W,tx=left?x-pad-w:x+pad;
  if(tx<4||tx+w>W-4||!free(tx-3,y-9,w+6,18))continue;
  boxes.push([tx-3,y-9,w+6,18]);
  ctx.beginPath();ctx.moveTo(sx[l.i],sy[l.i]);ctx.lineTo(x,y);ctx.strokeStyle=rgba(c,now?1:mine?.55:.2);ctx.lineWidth=now?2:1;ctx.setLineDash(now?[]:[3,4]);ctx.stroke();ctx.setLineDash([]);
  if(now)glow(l.i,x,y,30,1);
  if(l.kind)tile(l.kind,kits[l.i].server,x,y,28,c);
  else{hexagon(x,y,now?6:mine?4.5:3);ctx.fillStyle=mine?c:'#fff';ctx.fill();ctx.strokeStyle=rgba(c,mine?1:.6);ctx.lineWidth=1.2;ctx.stroke();}
  ctx.textAlign='left';ctx.lineWidth=4;ctx.lineJoin='round';ctx.strokeStyle='rgba(252,253,252,.9)';ctx.strokeText(l.name,tx,y);
  ctx.fillStyle=mine?c:'rgba(20,35,29,.66)';ctx.fillText(l.name,tx,y);
 }
 if(picking)choosing(op,time);
 // Every agent keeps the logo of its chosen service beside it
 if(!picking)for(const t of hits){
  if(!(time>=picked[t.i]?.mcp))continue;
  tile('mcp',kits[t.i].server,sx[t.i]+t.r+(t.big?16:13),sy[t.i]-t.r+2,t.big?32:25,COLORS[t.i]);
 }
 for(const t of hits.toReversed?.()??[...hits].reverse()){
  const {i}=t,c=COLORS[i],x=sx[i],y=sy[i];
  if(picking&&!t.big)continue;
  if(t.big&&!reduced.matches)for(let k=0;k<2;k++){const f=(clock*.5+k*.5)%1;hexagon(x,y,t.r+f*44);ctx.strokeStyle=rgba(c,.55*(1-f));ctx.lineWidth=1.5;ctx.stroke();}
  hexagon(x,y,t.r+3);ctx.fillStyle='#fff';ctx.fill();hexagon(x,y,t.r);ctx.fillStyle=c;ctx.fill();ctx.strokeStyle=c;ctx.lineWidth=2;ctx.stroke();
  ctx.save();ctx.translate(x,y);ctx.scale(t.r/21,t.r/21);ctx.translate(-12,-12);ctx.strokeStyle='#fff';ctx.lineWidth=t.big?1.9:2.1;ctx.lineCap=ctx.lineJoin='round';ctx.stroke(icons[i]);ctx.restore();
  if(!t.named)continue;
  ctx.font=`${t.big?700:600} ${t.size}px system-ui,sans-serif`;ctx.textAlign='center';
  const bh=t.size+(t.big?15:11);ctx.fillStyle=t.big?c:'#fff';ctx.fillRect(t.x-t.w/2,t.y-bh/2,t.w,bh);
  if(!t.big){ctx.strokeStyle=rgba(c,.75);ctx.lineWidth=1;ctx.strokeRect(t.x-t.w/2+.5,t.y-bh/2+.5,t.w-1,bh-1);}
  ctx.fillStyle=t.big?'#fff':INK;ctx.fillText(roles[i],t.x,t.y);
 }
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
  row.append(text('span','#'+n),text('span',o.pick?'Chọn '+(o.pick==='skill'?'kỹ năng':o.label)+(done?': '+choice(o.role,o.pick).name:''):o.label),text('span',live?'CHẠY':o.label==='human.required'?'CHỜ NGƯỜI':o.bad?'TRẢ LẠI':'XONG'));return row;}).reverse()));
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
function kit(who,time){
 by('net-kit').replaceChildren(...(who<0?[]:Object.keys(PICKS)).map(kind=>{
  const done=time>=picked[who]?.[kind],c=choice(who,kind),row=document.createElement('div'),dt=document.createElement('dt'),box=document.createElement('dd'),name=document.createElement('dd');
  dt.textContent=PICKS[kind];box.className='net-tile';
  const logo=done&&kind==='mcp'&&logos[c.id];
  if(logo){const img=new Image();img.src=logo.src;img.alt='';box.classList.add('logo');box.append(img);}else box.innerHTML=window.officeIcons.svg(kind);
  name.textContent=done?c.name:'Chưa chọn';if(!done)name.className='wait';row.append(dt,box,name);return row;}));
}
function caption(time){
 const op=opAt(time),pass=passAt(time),over=time>=end,waiting=over&&scenario.value==='reject';
 const formed=Math.round(formedAt(time)*100);
 by('net-formed').textContent=waiting?'Chờ người quyết định':formed===100?'Đã bàn giao':'Đã dệt '+formed+'%';
 lanes.style.setProperty('--t',time/total);if(!seeking)seek.value=time/total*1000;
 drawHand(time,clock);progress(time);
 const key=[ops.indexOf(op),!!pass,over,focus,op?.pick&&time>=picked[op.role][op.pick]].join();if(key===shown)return;shown=key;
 const who=focus??(over||!op?-1:op.role),policy=focus===null?null:window.officePolicies[squad.value][focus];
 by('net-role').textContent=who<0?(over?'Kết thúc':'Chuẩn bị'):roles[who];
 by('net-role').style.color=who<0?SEAL:COLORS[who];
 by('net-action').textContent=policy?policy.specialty:over?(waiting?'Cần người quyết định':'Sản phẩm đã bàn giao'):!op?'Yêu cầu vừa đến':op.pick?'Chọn '+(op.pick==='skill'?'kỹ năng':op.label):SAY[op.label];
 by('net-detail').textContent=policy?policy.output:over?(waiting?'Bản nháp bị trả lại 3 lần nên quy trình dừng.':'Nhật ký đã được đối chiếu.'):!op?'Chưa có gì được tạo.':pass?'Chuyển sang '+roles[pass.to]:!op.pick?op.label:time>=picked[op.role][op.pick]?choice(op.role,op.pick).name:'Đang so các lựa chọn';
 kit(who,time);panels(time,who);
 seek.setAttribute('aria-valuetext',by('net-role').textContent+': '+by('net-action').textContent);
 lanes.querySelectorAll('.net-lane').forEach(l=>{const i=+l.dataset.role;l.classList.toggle('on',i===who);l.firstChild.setAttribute('aria-pressed',focus===i);});
}
function setup(){
 buildTimeline();buildLeaves();buildPanels();shown='';by('net-product').textContent='Sản phẩm: '+profiles[squad.value][1];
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
 setView(active,dt,clock);draw(time,clock,active);caption(time);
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
 if(Math.hypot(e.clientX-drag.x,e.clientY-drag.y)<5){const r=canvas.getBoundingClientRect(),x=e.clientX-r.left,y=e.clientY-r.top,hit=hits.findLast(t=>Math.abs(x-t.x)<t.w/2+26&&y>t.y-t.r*2-24&&y<t.y+14);focus=hit&&hit.i!==focus?hit.i:null;dragYaw=dragPitch=0;}
 drag=null;wake();};
canvas.onpointercancel=()=>{drag=null;};
canvas.addEventListener('wheel',e=>{e.preventDefault();zoom=clamp(zoom*Math.exp(-e.deltaY*.001),.7,1.9);wake();},{passive:false});
const current=window.officeActiveAgent;if(current&&profiles[current.squad])squad.value=current.squad;
setup();label();
})();
