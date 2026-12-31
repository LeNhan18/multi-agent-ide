(() => {
'use strict';
// Agent network: shows a real run of the squad, live or afterwards, from the events the backend recorded.
// Each agent is a card, each handoff
// a bundle of fine strands (after Holten's edge bundling: strands that share a direction share a path).
// Every small node is one real thing the run touched: a file, a command or a search, tied to each agent that used it. Every state is a function of the replay time, so
// the timeline can be scrubbed both ways. Steps are drawn at a readable pace; real durations are in the text.
const {profiles}=window.officeSquads;
const OWN=['#0b7285','#a61e4d','#5c7a00'],SHADES=['#2f9468','#2b8a83','#5f8f2f'],COLORS=['#0f7a55','#d9480f','#c2185b','#946c00','#1f6fd1','#5f45d8',...OWN];
const SEAL='#0f7a55',ALERT='#d92d20',PAPER='#fcfdfc',INK='#14231d';
const GLYPHS=window.officeIcons.roles;
const SIX=[4,5,0,1,2,3];let FLOW=SIX;
const SAY={
 'task.scoped':'Chốt phạm vi','inputs.prepared':'Đầu vào đã sẵn sàng','work.started':'Giao việc','review.requested':'Gửi duyệt',
 'review.approved':'Duyệt','review.rejected':'Trả lại','work.retried':'Giao làm lại','delivery.started':'Cho phép bàn giao',
 'part.given':'Giao phần việc','part.returned':'Nộp phần việc','delivery.completed':'Bàn giao xong','human.required':'Cần người quyết định'
};
const AIS={claude:'Claude',gpt:'GPT',gemini:'Gemini'};
const named=list=>(list||'').split(',').filter(Boolean).map(id=>AIS[id]||id).join(', ');
const ENDINGS={done:['Đã xong','Câu trả lời đã ở trong chat.'],needs_human:['Cần bạn quyết định','Xem câu trả lời trong chat rồi nhắn tiếp.'],
 failed:['Bị lỗi','Xem lỗi trong chat. Bấm Chạy tiếp ở đó để làm lại từ bước lỗi.'],stopped:['Đã dừng','Bấm Chạy tiếp trong chat để làm tiếp từ bước đang dở.']};
// How complete the deliverable is when a status is reached.
const FORMED={SCOPING:.15,READY:.38,WORKING:.4,IN_REVIEW:.8,CHANGES_REQUESTED:.46,APPROVED:.9,DELIVERING:.92,DELIVERED:1,WAITING_FOR_HUMAN:.46};
const host=document.getElementById('network');
host.innerHTML=`<div class="net-head"><button type="button" id="net-back" hidden>Quay lại chat</button><p id="net-about" role="status"></p>
<div class="net-controls"><label>Lượt làm việc <select id="net-run"></select></label><label>Tốc độ <select id="net-speed"><option value=".5">0,5×</option><option value="1" selected>1×</option><option value="2">2×</option></select></label><button type="button" class="primary" id="net-play">Phát</button></div></div>
<div class="net-stage"><canvas id="net-canvas" role="img" aria-label="Mạng lưới 3D nối sáu agent và luồng bàn giao"></canvas>
<div class="net-now"><span id="net-role"></span><strong id="net-action"></strong><p id="net-detail"></p></div>
<p class="net-tip" id="net-tip" hidden></p>
<div class="net-product"><span id="net-product"></span><strong id="net-formed"></strong></div></div>
<p class="net-key"><span class="read">Tệp đã đọc</span><span class="edit">Tệp đã sửa</span><span class="run">Lệnh</span><span class="find">Tìm kiếm</span><span class="tool">Công cụ khác</span><em>Dây nối tới agent đã dùng. Rê chuột vào node để xem chi tiết.</em></p>
<section class="net-work"><h2 id="net-work-title"></h2><p id="net-work-task"></p><ul id="net-work-tools"></ul><pre id="net-work-text" tabindex="0"></pre></section>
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
const picker=by('net-run'),speed=by('net-speed'),play=by('net-play'),seek=by('net-seek'),lanes=by('net-lanes');
const icons=GLYPHS.map(d=>new Path2D(d));
// Branches of a squad's producer come after the six fixed roles; their picture follows their name
const kidsOf=()=>run?.squad&&run.kids?.length?run.kids:[],KIDS=[[/front|giao diện|\bui\b|web|màn hình/i,'screen'],[/back|máy chủ|server|\bapi\b/i,'server'],[/test|kiểm thử/i,'check'],[/dữ liệu|data|sql/i,'board'],[/.*/,'code']],iconPaths=new Map();
const isKid=i=>i>=6&&!made4();
const kidGlyph=i=>window.officeIcons.path(KIDS.find(([test])=>test.test(kidsOf()[i-6]?.name||''))[1]),iconOf=i=>{const d=i>=6&&!made4()?kidGlyph(i):GLYPHS[glyphOf(i)];if(!iconPaths.has(d))iconPaths.set(d,new Path2D(d));return iconPaths.get(d);};
// A team made for one request: its members come with the run, and several of them work at once
const made4=()=>run?.team?.length>2?run.team:null,aiOf=i=>made4()?made4()[i]?.provider||'':i>=6?kidsOf()[i-6]?.provider||'':run?.agents[i]||'',lastOne=()=>made4()?made4().length-1:2;
const glyphOf=i=>made4()?i===0?4:i===lastOne()?1:[0,5,3,2][(i-1)%4]:i;
const reduced=matchMedia('(prefers-reduced-motion: reduce)');
const TAU=Math.PI*2,clamp=(v,a=0,b=1)=>Math.max(a,Math.min(b,v)),ease=t=>t*t*(3-2*t),mix=(a,b,t)=>a+(b-a)*t;
const rgba=(hex,a)=>{const v=parseInt(hex.slice(1),16);return `rgba(${v>>16},${v>>8&255},${v&255},${a})`;};

/* ---------- Timeline ---------- */
const INTRO=.6,OUTRO=2.2,lasts=p=>p.end-p.start;
let run=null,events=[],roles=profiles.general[2],ops=[],passes=[],total=1,end=0,live=false;
const seconds=s=>s<60?Math.round(s)+' giây':Math.floor(s/60)+' phút '+Math.round(s%60)+' giây';
const status=()=>live?'running':run?.status??'';
// Real events in, a drawable timeline out. While a run is live its last step stays open.
function buildTimeline(){
 const mates=made4();const kids=kidsOf();roles=mates?mates.map(m=>m.name):[...(profiles[run?.squad]??profiles.general)[2],...kids.map(k=>k.name)];FLOW=mates?mates.map((_,i)=>i):[4,5,0,...kids.map((_,i)=>6+i),1,2,3];arrange();items=[];ops=[];passes=[];let t=INTRO,formed=0,begin=INTRO;
 const push=(op,dur)=>{ops.push({...op,start:t,end:t+dur});t+=dur;};
 events.forEach((e,k)=>{
  const bad=e.status==='failed'||e.label==='review.rejected'||e.label==='human.required';
  if(e.kind==='pass'){
   const quick=e.label==='part.given'||e.label==='part.returned',PASS=quick?.7:2.4;
   push({role:e.role,label:SAY[e.label]||e.label,event:true,bad,at:e.at},quick?.25:.55);
   passes.push({from:e.role,to:e.to_role,type:e.label,status:e.status,begin,start:t,end:t+PASS,was:formed,now:FORMED[e.status]??formed});
   formed=FORMED[e.status]??formed;t+=PASS;begin=t;
  }else if(e.kind==='start'||e.kind==='tool'){
   const it=e.kind==='tool'?itemOf(e):null;
   const ai=e.provider&&aiOf(e.role).includes(',')?named(e.provider)+': ':'';
   push({role:e.role,label:ai+e.label,detail:e.detail,at:e.at,until:events[k+1]?.at,open:live&&k===events.length-1,it,bad:e.label==='Lệnh bị chặn'},e.kind==='start'?1:.85);
  }else if(e.kind==='done')push({role:e.role,label:e.status==='failed'?'Bị lỗi':'Xong phần việc',detail:e.detail,at:e.at,bad},.5);
 });
 end=t;total=live?t+.01:t+OUTRO;
}
// One node per file, command or search. A file that several agents used stays one node, tied to all of them.
const KIND={'Đọc Word':'read','Đọc Excel':'read','Đọc PowerPoint':'read','Đọc PDF':'read','Viết Word':'edit','Sửa Word':'edit','Ghi Excel':'edit','Vẽ biểu đồ Excel':'edit','Xuất bảng ra Excel':'edit','Xem bảng số liệu':'read','Tính trên bảng số liệu':'read','Tính toán':'run','Viết PowerPoint':'edit','Sửa PowerPoint':'edit','Tìm tệp Office':'find','Tìm trong Notion':'find','Đọc tệp':'read','Sửa tệp':'edit','Viết tệp':'edit','Tìm tệp':'find','Tìm trong tệp':'find','Tìm trên web':'find','Chạy lệnh':'run','Chạy lệnh trong sandbox':'run','Chạy kiểm tra':'run','Lệnh bị chặn':'run'};
let items=[];
function itemOf(e){
 const kind=KIND[e.label]||'tool',file=kind==='read'||kind==='edit';
 let full=(e.detail||'').trim();if(file)full=full.replace(/\\/g,'/').replace(/^.*\/\.agent-(?:worktrees|drafts)\/[^/]+\//,'').replace(/^\.\//,'');
 const far=p=>/^(?:\/|[A-Za-z]:\/)/.test(p),same=(a,b)=>a===b||(far(a)&&!far(b)&&a.endsWith('/'+b));
 let it=full?items.find(o=>file?o.file&&(same(o.full,full)||same(full,o.full)):!o.file&&o.kind===kind&&o.full===full):items.find(o=>!o.full&&o.label===e.label&&o.home===e.role);
 if(!it)items.push(it={file,kind,full,label:e.label,home:e.role,name:file&&full?full.split('/').filter(Boolean).at(-1):full.split('\n')[0]||e.label});
 else if(file&&far(it.full)&&!far(full))it.full=full;
 return it;
}
const shortPath=p=>p.replace(/^.*[\\/]\.agent-(?:worktrees|drafts)[\\/][^\\/]+[\\/]/,'');
const ended=t=>!live&&run&&t>=end;
const opAt=t=>{let found=null;for(const o of ops)if(o.start<=t)found=o;return found;};
const passAt=t=>passes.find(p=>t>=p.start&&t<p.end);
function formedAt(t){
 let value=0;
 for(const p of passes){
  if(t<p.begin)break;
  value=p.now>=p.was?mix(p.was,p.now,clamp((t-p.begin)/(p.start-p.begin))):mix(p.was,p.now,ease(clamp((t-p.start+.35)/.7)));
 }
 return passes.length?value:!live&&run?.status==='done'?1:0;
}

/* ---------- Graph ---------- */
const HUB6=[[-.05,.2,.6],[1.85,-1.4,.3],[3.75,.1,-.1],[2.05,1.65,-.5],[-3.1,.75,.1],[-1.75,-1.3,.3]];let HUB=HUB6;
// What feeds the work, on the left, and what comes out, on the right
const PORTS=[['Yêu cầu',-5.3,1.25,0],['Bộ nhớ chung',-5.2,-.35,.3],['Tài liệu',-4.6,-1.85,.2],['Sản phẩm',5.35,-.75,0]];
const FEEDS6=[[0,4],[0,5],[1,4],[1,5],[1,0],[2,5],[2,0]];let FEEDS=FEEDS6; // [port, agent]
const MOST=14;                                          // nodes named around one agent; the rest share one
let seed=1;const rnd=()=>(seed=seed*16807%2147483647)/2147483647;
const X=[],Y=[],Z=[],port=[];let around=[];                  // points 0-5 are the agents
const point=(x,y,z)=>X.push(x)&&Y.push(y)&&Z.push(z)-1;
let strands=[];
let FIXED=0;
// Agents first, then the ports. A team stands as lead, its members in one or two columns, and the one who joins their work
function arrange(){
 const mates=made4(),n=mates?mates.length-2:0;
 (mates?OWN:SHADES).forEach((c,i)=>{COLORS[6+i]=c;});
 HUB=mates?mates.map((_,i)=>{if(i===0)return[-3.3,.1,.2];if(i===n+1)return[3.55,.1,0];return[0,n>1?1.6-(i-1)*((n<4?3.15:3.7)/(n-1)):.1,((i*5)%3-1)*.08];}):HUB6;
 // The producer's branches stand above it, a third one below; the auditor makes room
 if(!mates&&kidsOf().length)HUB=[...HUB6.slice(0,3),[3.55,1.75,-.5],...HUB6.slice(4),...[[-.95,1.38,.5],[.85,1.38,.5],[.95,-.75,.5]].slice(0,kidsOf().length)];
 FEEDS=mates?[[0,0],[1,0],[2,0]]:FEEDS6;
 X.length=Y.length=Z.length=port.length=0;HUB.forEach(h=>point(...h));PORTS.forEach(([,...at])=>port.push(point(...at)));FIXED=X.length;
}
arrange();
let nodes=[];
function buildNodes(){
 const usedBy=new Map(items.map(it=>[it,[]]));for(const o of ops)if(o.it)usedBy.get(o.it).push(o);
 const list=items.map(it=>({...it,it,uses:usedBy.get(it),roles:[...new Set(usedBy.get(it).map(o=>o.role))]}));
 nodes=[];
 for(let i=0;i<HUB.length;i++){
  const weight=o=>(o.kind==='edit'||o.uses.some(u=>KIND[u.label]==='edit')?4:0)+(o.roles.length>1?2:0)+(o.kind==='run'?1:0);
  const mine=list.filter(o=>o.home===i),kept=mine.length>MOST?new Set([...mine].sort((a,b)=>weight(b)-weight(a)).slice(0,MOST-1)):null;
  const shown=kept?mine.filter(o=>kept.has(o)):mine,rest=kept?mine.filter(o=>!kept.has(o)):[];
  if(rest.length)shown.push({kind:'more',home:i,rest,name:'+'+rest.length+' mục khác',uses:rest.flatMap(o=>o.uses).sort((a,b)=>a.start-b.start),roles:[...new Set(rest.flatMap(o=>o.roles))]});
  // Two fans, left and right of the card, so every name has a line of its own
  const right=Math.ceil(shown.length/2);
  shown.forEach((o,k)=>{
   // What a branch touches opens to its outer side, away from the other branch
   const out=isKid(i),side=out?(i===6?-1:1):k%2?-1:1,row=out?k:k>>1,rows=out?shown.length:side>0?right:shown.length-right,v=rows>1?row/(rows-1)*2-1:0,high=Math.min(1.25,.2*(rows-1));
   o.side=side;o.n=point(HUB[i][0]+side*((isKid(i)?.86:1.18)+.42*(1-v*v)),HUB[i][1]-v*high+(out?high*.55:rows===1?.12:0),HUB[i][2]+((k*7%5)-2)*.05);nodes.push(o);
  });
 }
 around=HUB.map((_,i)=>nodes.filter(o=>o.home===i).map(o=>o.n));
}
function buildStrands(){
 X.length=Y.length=Z.length=FIXED;strands=[];seed=4711;buildNodes();
 // Control points sit close to a shared spine, so strands part near the ends and run together between
 const strand=(a,b,kind,from,to,bend,loose,node)=>{
  const dx=X[b]-X[a],dy=Y[b]-Y[a],n=()=>(rnd()-.5)*loose;
  strands.push({a,b,kind,from,to,node,s:rnd(),
   c:point(X[a]+dx*.36-dy*bend+n(),Y[a]+dy*.2+dx*bend+n(),Z[a]+n()),d:point(X[b]-dx*.36-dy*bend+n(),Y[b]-dy*.2+dx*bend+n(),Z[b]+n())});
 };
 for(const o of nodes)for(const r of o.roles)strand(o.n,r,'near',r,r,r===o.home?0:.1,.04,o);
 for(const [q,i] of FEEDS)for(let k=0;k<7;k++)strand(port[q],i,'feed',q,i,.05,.42);
 for(const key of new Set(passes.map(p=>p.from+'-'+p.to))){const [f,t]=key.split('-').map(Number);const near=isKid(f)||isKid(t);for(let k=0;k<(near?4:14);k++)strand(f,t,'pass',f,t,near?-.05:-.17,near?.14:.5);}
 for(let k=0;k<9;k++)strand(lastOne(),port[3],'out',lastOne(),3,.05,.4);
}

/* ---------- Camera ---------- */
const HOME={x:.05,y:-.05,z:0,yaw:0,pitch:.1,zoom:1},cam={...HOME};
let W=0,H=0,dragYaw=0,dragPitch=0,zoom=1,quality=1,sx=[],sy=[],sp=[];
function setView(target,dt,clock,pass){
 let goal=HOME;
 if(target>=0){const h=HUB[target];goal={x:W<620?h[0]:h[0]*.94-.1,y:W<620?h[1]-.9:h[1]*.8+.12,z:h[2],yaw:0,pitch:.08,zoom:W<620?1.5:1.3};}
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
const FONT='"Segoe UI Variable Text","Segoe UI",system-ui,sans-serif';
const MONO='Consolas,ui-monospace,"Cascadia Mono",Menlo,monospace';
const MUTED='#596476',LINE='#d5ddd9';
let hits=[];
function box(x,y,w,h,r,fill,stroke,width=1,shadow=0){
 ctx.beginPath();ctx.roundRect(x,y,w,h,r);
 if(shadow){ctx.shadowColor='rgba(16,28,60,.16)';ctx.shadowBlur=shadow;ctx.shadowOffsetY=shadow*.3;}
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
 if(l.kind==='near'){
  const mine=l.node.uses.filter(u=>u.role===l.from&&time>=u.start);if(!mine.length)return [INK,.06,0];
  const now=mine.some(u=>time<u.end||(u.open&&live)),on=l.from===active;
  return [spent||mine.at(-1).bad?ALERT:COLORS[l.from],hover?(hover===l.node?.95:.14):now?.95:on?.6:active>=0?.2:.38,now?1:0];
 }
 if(l.kind==='feed'){const {share}=stateOf(l.to,time,active);return l.to===active?[COLORS[l.to],.3,1]:share?[COLORS[l.to],.13,0]:ink;}
 if(l.kind==='out'){const z=lastOne();return over&&!bad?[COLORS[z],.4,1]:active===z?[COLORS[z],.2,1]:ink;}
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
 const still=reduced.matches,p=clamp((time-pass.start)/lasts(pass)),{from:f,to:t}=pass,ax=sx[f],ay=sy[f],bx=sx[t],by=sy[t],dx=bx-ax,dy=by-ay;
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
 for(let k=0;k<12;k++){
  const late=k/12*.1,go=part(p,.29+late,.71+late),open=part(p,.71+late,.9+late);if(go<=0||open>=1||(open>0&&!around[t].length))continue;
  const [x,y]=onRoute(q,go),n=around[t][k%around[t].length];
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
 for(const [color,list] of dots){ctx.beginPath();for(let k=0;k<list.length;k+=3){ctx.moveTo(list[k]+list[k+2],list[k+1]);ctx.arc(list[k],list[k+1],list[k+2],0,TAU);}ctx.fillStyle=color;ctx.fill();}
}
// The small nodes. The shape tells what a node is; colour means it has been used, and by whom.
let hover=null,spots=[];
function mark(kind,x,y,r,color,used){
 ctx.beginPath();
 if(kind==='run')ctx.roundRect(x-r,y-r,r*2,r*2,2);
 else if(kind==='find'){ctx.moveTo(x,y-r*1.3);ctx.lineTo(x+r*1.3,y);ctx.lineTo(x,y+r*1.3);ctx.lineTo(x-r*1.3,y);ctx.closePath();}
 else ctx.arc(x,y,r,0,TAU);
 const open=kind==='tool'||kind==='more';ctx.fillStyle=!used?'#dde3ec':open?'#fff':color;ctx.fill();
 if(used&&open){ctx.strokeStyle=color;ctx.lineWidth=2;ctx.stroke();}
 if(used&&kind==='edit'){ctx.beginPath();ctx.arc(x,y,r+3,0,TAU);ctx.strokeStyle=color;ctx.lineWidth=1.5;ctx.stroke();}
}
function drawNodes(time,active,cards,blocked,small){
 spots=[];const taken=[...cards,...blocked],rows=[];
 for(const o of nodes){
  const x=sx[o.n],y=sy[o.n];if(!seen(x,y,-6)||cards.some(c=>x>c.x-4&&x<c.x+c.w+4&&y>c.y-4&&y<c.y+c.h+4))continue;
  const used=o.uses.filter(u=>time>=u.start),last=used.at(-1),now=Boolean(last)&&!ended(time)&&(time<last.end||(last.open&&live));
  const kind=o.kind==='more'?o.kind:used.some(u=>KIND[u.label]==='edit')?'edit':last?KIND[last.label]||o.kind:o.kind,color=last?.bad?ALERT:COLORS[last?.role??o.home];
  const r=(now?6:o.home===active||o===hover?4.6:3.6)*Math.min(1.15,sp[o.n]);
  if(last)spots.push({o,x,y});
  rows.push({o,x,y,used,last,now,kind,color,r,rank:o===hover?0:now?1:o.roles.includes(active)?2:o.roles.length>1?3:4});
 }
 for(const q of rows){ctx.globalAlpha=route&&q.o.home!==route.t?1-route.tight*.6:1;mark(q.kind,q.x,q.y,q.r,q.color,Boolean(q.last));}
 ctx.globalAlpha=1;
 // Names, the most useful first; one that would cover another or a card is left to the pointer
 for(const {o,x,y,last,now,color,r,rank} of rows.sort((a,b)=>a.rank-b.rank)){
  if(!last||(route&&route.tight>.15&&rank>1)||(small&&rank>0))continue;
  const strong=rank<2;ctx.font=(strong?'600':'500')+' 12.5px '+MONO;
  let label=o.name.length>26?(o.file?o.name.slice(0,12)+'…'+o.name.slice(-12):o.name.slice(0,25)+'…'):o.name;
  const w=ctx.measureText(label).width+(strong?14:4),h=strong?22:17;let b;
  for(const s of [o.side,-o.side,0,2]){b=s===0||s===2?{x:clamp(x-w/2,6,W-w-6),y:s?y-r-6-h:y+r+6,w,h}:{x:s>0?x+r+6:x-r-6-w,y:y-h/2,w,h};if(b.x>4&&b.x+w<W-4&&!taken.some(t=>b.x<t.x+t.w&&b.x+w>t.x&&b.y<t.y+t.h&&b.y+h>t.y))break;b=null;}
  if(!b)continue;taken.push({x:b.x-3,y:b.y,w:b.w+6,h:b.h});
  if(strong){box(b.x,b.y,w,h,5,color);ctx.font='600 12.5px '+MONO;ctx.fillStyle='#fff';}
  else{ctx.lineJoin='round';ctx.strokeStyle=PAPER;ctx.lineWidth=4;ctx.textAlign='left';ctx.textBaseline='middle';ctx.strokeText(label,b.x+2,b.y+h/2+.5);ctx.fillStyle=rank===2?color:MUTED;}
  ctx.textAlign='left';ctx.textBaseline='middle';ctx.fillText(label,b.x+(strong?7:2),b.y+h/2+.5);
 }
}
function tip(){
 const box=by('net-tip');box.hidden=!hover;if(!hover)return;
 const at=opNow,used=hover.uses.filter(u=>at>=u.start),say=new Map();for(const u of used){const k=roles[u.role]+': '+u.label.toLowerCase();say.set(k,(say.get(k)||0)+1);}
 const title=document.createElement('strong');title.textContent=hover.kind==='more'?hover.name:hover.full||hover.label;
 const lines=hover.kind==='more'?[...new Set(hover.rest.map(o=>o.name))].slice(0,10):[...say].map(([k,n])=>k+(n>1?' ('+n+' lần)':''));
 box.replaceChildren(title,...lines.map(t=>made('span',t)));
 const x=sx[hover.n],y=sy[hover.n];box.style.left=clamp(x+14,8,Math.max(8,W-box.offsetWidth-8))+'px';box.style.top=(y+18+box.offsetHeight>H?y-box.offsetHeight-14:y+18)+'px';
}
let opNow=0;
function ports(delivered,area){
 PORTS.forEach(([name],k)=>{
  const n=port[k],x=sx[n],y=sy[n],on=k<3||delivered;if(!seen(x,y,-20)||(area&&x>area.x-60&&x<area.x+area.w+40&&y>area.y-30&&y<area.y+area.h+20))return;
  ctx.beginPath();ctx.arc(x,y,6.5,0,TAU);ctx.fillStyle=on?INK:'#fff';ctx.fill();ctx.strokeStyle=on?INK:'#9aa7a0';ctx.lineWidth=1.5;ctx.stroke();
  ctx.lineJoin='round';ctx.font='600 13px '+FONT;ctx.textAlign='center';ctx.textBaseline='middle';ctx.strokeStyle=PAPER;ctx.lineWidth=4;ctx.strokeText(name,x,y+20);text(name,x,y+20,'600 13px',INK,Infinity,'center');
 });
}
// The working agent's column: what it has done so far, newest last.
function column(role,op,time){
 const rows=new Map();
 for(const o of ops){
  if(o.role!==role||time<o.start)continue;
  const row=rows.get(o.label)||{label:o.label,n:0};rows.set(o.label,row);
  row.n++;row.on=time<o.end||(o.open&&live);row.done=!row.on;row.bad=o.bad;row.t=row.on?clamp((time-o.start)/(o.end-o.start)):0;
 }
 return [...rows.values()].map(r=>({...r,label:r.n>1?r.label+' ×'+r.n:r.label})).slice(-9);
}
function drawColumn(role,rows,card,small){
 const c=COLORS[role],h=small?30:34,gapY=small?6:8,w=small?Math.min(230,W-40):Math.min(268,W-card.x-card.w-96),total=rows.length*(h+gapY)-gapY;
 const x=small?(W-w)/2:card.x+card.w+72,y0=small?card.y+card.h+26:clamp(card.y+card.h/2-total/2,78,Math.max(78,H-total-16));
 rows.forEach((row,k)=>{
  const y=y0+k*(h+gapY),mid=y+h/2,ax=card.x+card.w,ay=card.y+card.h/2,color=row.bad?ALERT:c;
  if(!small){
   ctx.beginPath();ctx.moveTo(ax,ay);ctx.bezierCurveTo(ax+40,ay,x-40,mid,x,mid);ctx.strokeStyle=row.on||row.done?rgba(color,row.on?.9:.4):LINE;ctx.lineWidth=row.on?2:1.25;ctx.stroke();
   if(row.on&&row.t&&!reduced.matches){const t=ease(row.t),u=1-t,bx=u*u*u*ax+3*u*u*t*(ax+40)+3*u*t*t*(x-40)+t*t*t*x,by=u*u*u*ay+3*u*u*t*ay+3*u*t*t*mid+t*t*t*mid;ctx.beginPath();ctx.arc(bx,by,4,0,TAU);ctx.fillStyle=color;ctx.fill();}
  }
  box(x,y,w,h,8,row.on?tint(color):'#fff',row.on?color:row.done?rgba(color,.45):LINE,row.on?1.5:1);
  let left=x+12;
  ctx.beginPath();ctx.arc(x+15,mid,3.5,0,TAU);ctx.fillStyle=row.on||row.done?color:'#c3ccc7';ctx.fill();left=x+27;
  text(row.label,left,mid+.5,(row.on?'600':'400')+' 13.5px',row.on||row.done?INK:MUTED,x+w-left-(row.done?28:12));
  if(row.done)checkmark(x+w-15,mid,color);
  ctx.globalAlpha=1;
 });
 return {x:x-20,y:y0-8,w:w+28,h:total+16};
}
const tint=hex=>{const v=parseInt(hex.slice(1),16);return `rgb(${[v>>16,v>>8&255,v&255].map(q=>Math.round(255-(255-q)*.1)).join()})`;};
// Members of a team work at the same time: busy from the start of a step until it is reported done
const busyAt=(role,time)=>{const mine=ops.filter(o=>o.role===role&&!o.event&&o.start<=time);return mine.length>0&&mine.at(-1).label!=='Xong phần việc'&&mine.at(-1).label!=='Bị lỗi';};
function stateOf(role,time,active){
 const mine=ops.filter(o=>o.role===role),done=mine.filter(o=>time>=o.end&&!(o.open&&live)).length,failed=mine.some(o=>o.bad&&!o.event&&!o.it&&time>=o.start);
 const working=!ended(time)&&(made4()||role>=6?busyAt(role,time):role===active);
 return {share:mine.length?done/(mine.length+(live&&working?1:0)):0,
  label:!run||!mine.length?(live?'Chưa tới lượt':'Không tham gia'):failed?'Bị lỗi':working?'Đang làm':role===0&&kidsOf().some((_,k)=>busyAt(6+k,time))?'Chờ nhánh':done===mine.length?'Đã xong':done?'Chờ lượt tiếp':'Chưa tới lượt'};
}
function cardAt(i,active,time){
 const small=W<620;
 // A branch is a small card near its parent, and stays small while it works
 if(isKid(i)){ctx.font='600 12px '+FONT;const w=small?30:Math.max(112,ctx.measureText(roles[i]).width+46),h=small?30:36;return{i,kid:true,big:false,compact:small,on:busyAt(i,opNow)&&!ended(opNow),x:clamp(sx[i]-w/2,6,Math.max(6,W-w-6)),y:sy[i]-h/2,w,h};}
 const big=i===active&&!(small&&route),h=big?56:46;
 ctx.font=`600 ${big?15.5:14}px ${FONT}`;
 const compact=small&&!big,w=compact?h:Math.max(big?190:166,Math.min(250,ctx.measureText(roles[i]).width+h+16));
 if(made4()&&!small&&i!==active&&busyAt(i,opNow)&&!ended(opNow))return{i,big:true,compact:false,x:sx[i]-Math.max(190,w)/2,y:sy[i]-28,w:Math.max(190,w),h:56};
 let x=sx[i]-w/2;if(seen(sx[i],sy[i],-10))x=clamp(x,10,Math.max(10,W-w-10));
 return {i,big,compact,x,y:sy[i]-h/2,w,h};
}
function drawCard(c,time,active){
 const color=COLORS[c.i],{share,label}=stateOf(c.i,time,active),t=c.h-(c.kid?12:14),in_=c.kid?6:7;
 box(c.x,c.y,c.w,c.h,c.kid?9:11,'#fff',c.big||c.on?color:LINE,c.big?2:c.on?1.5:1,c.big?22:c.kid?5:9);
 box(c.x+in_,c.y+in_,t,t,c.kid?6:8,share>0||c.i===active?color:'#eef2f0');
 ctx.save();ctx.translate(c.x+in_+t/2,c.y+in_+t/2);ctx.scale(t/38,t/38);ctx.translate(-12,-12);ctx.strokeStyle=share>0||c.i===active?'#fff':MUTED;ctx.lineWidth=1.9;ctx.lineCap=ctx.lineJoin='round';ctx.stroke(iconOf(c.i));ctx.restore();
 if(c.kid&&!c.compact){
  const left=c.x+t+13;
  text(roles[c.i],left,c.y+c.h/2-6,'600 12px',INK,c.x+c.w-left-6);text(c.on?'Đang làm':label==='Chưa tới lượt'?'Chờ':label,left,c.y+c.h/2+8,'400 10.5px',c.on?color:MUTED,c.x+c.w-left-6);
 }else if(!c.compact){
  const left=c.x+t+17;
  text(roles[c.i],left,c.y+c.h/2-(c.big?8:7),`600 ${c.big?15.5:14}px`,INK,c.x+c.w-left-8);
  text([named(aiOf(c.i)),label].filter(Boolean).join(' · '),left,c.y+c.h/2+(c.big?11:10),'400 12.5px',c.big?color:MUTED,c.x+c.w-left-10);
 }
 if(c.kid&&c.on&&share>0){ctx.save();ctx.beginPath();ctx.roundRect(c.x+1,c.y+1,c.w-2,c.h-2,8);ctx.clip();ctx.fillStyle=color;ctx.fillRect(c.x,c.y+c.h-3,c.w*share,3);ctx.restore();}
 if(c.big&&share>0){ctx.save();ctx.beginPath();ctx.roundRect(c.x+1,c.y+1,c.w-2,c.h-2,10);ctx.clip();ctx.fillStyle=color;ctx.fillRect(c.x,c.y+c.h-4,c.w*share,4);ctx.restore();}
 ctx.globalAlpha=1;
}
function draw(time,clock,active){
 const dpr=Math.min(devicePixelRatio||1,2)*quality;if(canvas.width!==Math.round(W*dpr))resize(); // moved to a screen with another scale
 ctx.setTransform(dpr,0,0,dpr,0,0);
 const pass=passAt(time),op=opAt(time),over=ended(time),small=W<620;
 const bad=pass?.type==='review.rejected'||pass?.type==='human.required'||(over&&run.status!=='done');
 ctx.fillStyle=PAPER;ctx.fillRect(0,0,W,H);
 if(active>=0)glow(isKid(active)?0:active,sx[active],sy[active],isKid(active)?150:300,isKid(active)?.3:.42);
 gather(time,pass,bad);
 web(time,clock,active,pass,bad,over);
 drawRoute();
 // Quiet corners behind the captions
 for(const [x,y,rx,ry] of small?[[0,0,300,130],[W,H,330,90]]:[[0,0,400,150],[W,0,380,110]]){
  ctx.save();ctx.translate(x,y);ctx.scale(rx,ry);const g=ctx.createRadialGradient(0,0,0,0,0,1);g.addColorStop(0,'rgba(252,253,252,.97)');g.addColorStop(.65,'rgba(252,253,252,.88)');g.addColorStop(1,'rgba(252,253,252,0)');ctx.fillStyle=g;ctx.fillRect(-1,-1,2,2);ctx.restore();
 }
 const cards=FLOW.map(i=>cardAt(i,active,time)),main=cards.find(c=>c.i===active);
 // Agents that used no file or tool still show their steps beside the card
 let rows=main&&(focus!==null||!pass)&&(small||!around[active].length)?column(active,op,time):[];
 if(small&&rows.length>4){const at=rows.findIndex(q=>q.on);rows=rows.slice(clamp((at<0?rows.length:at+1)-4,0,rows.length-4)).slice(0,4);}
 // The column's place is needed first, so cards behind it can step back
 const area=rows.length?(small?{x:0,y:main.y+main.h+10,w:W,h:rows.length*36+24}:{x:main.x+main.w+20,y:0,w:Math.min(268,W-main.x-main.w-96)+70,h:H}):null;
 const meets=(c,q)=>c.x<q.x+q.w&&c.x+c.w>q.x&&c.y<q.y+q.h&&c.y+c.h>q.y,caption={x:0,y:0,w:Math.min(W*.6,330),h:small?84:100},corner={x:W-240,y:0,w:240,h:70};
 // Cards that would sit under the column or the caption, or are half out of view, are left out
 const clear=c=>seen(sx[c.i],sy[c.i],-10)&&c.y>8&&c.y+c.h<H-8&&!meets(c,caption)&&(small||!meets(c,corner))&&!(area&&meets(c,area));
 for(const c of cards)if(c!==main&&clear(c))drawCard(c,time,active);
 ports(over&&!bad,area);
 drawNodes(time,active,cards.filter(c=>c===main||clear(c)),[caption,corner,...PORTS.map((_,k)=>({x:sx[port[k]]-45,y:sy[port[k]]-10,w:90,h:42})),...(area?[area]:[])],small);
 opNow=time;tip();
 if(rows.length){if(!small){const w=area.w+60,g=ctx.createLinearGradient(area.x,0,area.x+w,0);for(const [at,a] of [[0,0],[.2,.78],[.75,.78],[1,0]])g.addColorStop(at,`rgba(252,253,252,${a})`);ctx.fillStyle=g;ctx.fillRect(area.x,0,w,H);}drawColumn(active,rows,main,small);}
 if(main)drawCard(main,time,active);
 hits=cards.filter(c=>c===main||clear(c));
}

/* ---------- Panels ---------- */
const hand=by('net-hand'),hctx=hand.getContext('2d');
const nextPass=time=>passes.findLast(p=>time>=p.begin)??passes[0];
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
  c.save();c.translate(x,y);c.scale(.78,.78);c.translate(-12,-12);c.strokeStyle='#fff';c.lineWidth=2;c.lineCap=c.lineJoin='round';c.stroke(iconOf(i));c.restore();
 }
}
function progress(time){
 const share=ended(time)&&run.status==='done'?1:formedAt(time);by('net-percent').textContent=Math.round(share*100)+'%';
 by('net-ring').querySelectorAll('line').forEach((l,k)=>{l.style.opacity=k<share*48?1:.16;});
 by('net-track').querySelectorAll('i').forEach((b,k)=>{const [a,z]=span(k);b.style.transform=`scaleX(${clamp((time-a)/(z-a))})`;});
}
const made=(tag,value,cls)=>{const e=document.createElement(tag);e.textContent=value;if(cls)e.className=cls;return e;};
// What one agent was asked, which files and commands it touched, and what it handed over. All from the run.
function work(who){
 const mine=events.filter(e=>e.role===who),starts=mine.filter(e=>e.kind==='start'),done=mine.findLast(e=>e.kind==='done'),task=starts.at(-1);
 const plan=events.find(e=>e.kind==='plan'&&who===4&&!made4());let divided='';
 if(plan)try{const p=JSON.parse(plan.detail);divided='Phạm vi: '+p.scope+'\n\nTiêu chí:\n'+p.criteria.map(c=>'- '+c).join('\n')+'\n\n'+roles[5]+': '+p.specialist+'\n'+roles[0]+': '+p.producer+'\n'+roles[1]+': '+p.reviewer;}catch{}
 by('net-work-title').textContent=who<0?(run?'Yêu cầu':''):roles[who]+(aiOf(who)?' · '+named(aiOf(who)):'');
 by('net-work-task').textContent=who<0?run?.request||'':task?'Việc: '+task.detail:run?'Chưa được giao việc trong lượt này.':'';
 by('net-work-tools').replaceChildren(...(who<0?[]:mine.filter(e=>e.kind==='tool').slice(-12)).map(e=>made('li',e.label+(e.detail?': '+shortPath(e.detail):''))));
 const results=aiOf(who).includes(',')?mine.filter(e=>e.kind==='done').map(e=>named(e.provider)+':\n'+e.detail).join('\n\n'):done?.detail;
 by('net-work-text').textContent=who<0?'':divided||results||'';by('net-work-text').hidden=!by('net-work-text').textContent;
}
function panels(time,who){
 const op=opAt(time),at=ops.indexOf(op),pass=passAt(time),over=ended(time),p=nextPass(time);
 work(who);
 by('net-count').textContent=(at+1)+'/'+ops.length;
 by('net-log').replaceChildren(...(at<0?[made('li','Chưa có sự kiện.','none')]:ops.slice(Math.max(0,at-4),at+1).map((o,k,a)=>{
  const n=at-a.length+2+k,now=o.open&&live,row=document.createElement('li');row.style.setProperty('--c',COLORS[o.role]);
  if(now)row.className='live';else if(o.bad)row.className='alert';
  const say=made('span',o.label+(o.detail&&!o.bad?': '+shortPath(o.detail):''));say.title=say.textContent;
  row.append(made('span','#'+n),say,made('span',now?'Đang chạy':o.until?seconds(o.until-o.at):o.bad?'Chú ý':'Xong'));return row;}).reverse()));
 for(const row of by('net-bars').children){const i=+row.dataset.role,n=ops.filter((o,k)=>k<=at&&o.role===i).length;row.classList.toggle('on',i===who);row.querySelectorAll('i').forEach((b,k)=>b.classList.toggle('on',k<n));row.lastChild.textContent=n;}
 by('net-hand-state').textContent=!p?'':pass?'Đang chuyển':'Gần nhất';
 by('net-hand-text').textContent=p?roles[p.from]+' → '+roles[p.to]:'Chưa có bàn giao.';
 by('net-step').textContent=over?ENDINGS[run.status][0]:run?passes.filter(x=>time>=x.end).length+' lần bàn giao':'';
}
function buildPanels(){
 const steps=[...passes.map(p=>p.from),passes.at(-1)?.to??0];
 by('net-bars').innerHTML=FLOW.map(i=>`<div data-role="${i}" style="--c:${COLORS[i]}"><span></span><b>${'<i></i>'.repeat(Math.min(24,ops.filter(o=>o.role===i).length))}</b><em>0</em></div>`).join('');
 for(const r of by('net-bars').children)r.firstChild.textContent=r.firstChild.title=roles[+r.dataset.role];
 by('net-track').innerHTML=steps.map(i=>`<b style="--c:${COLORS[i]}"><i></i></b>`).join('');
 by('net-ring').innerHTML=Array.from({length:48},(_,k)=>{const a=k/48*TAU-TAU/4,c=Math.cos(a),s=Math.sin(a),t=INTRO+(k+.5)/48*(end-INTRO),i=steps[steps.findIndex((_,n)=>t<span(n)[1])]??3;return `<line x1="${40+c*27}" y1="${40+s*27}" x2="${40+c*36}" y2="${40+s*36}" stroke="${COLORS[i]}"/>`;}).join('');
}

/* ---------- Caption and timeline ---------- */
let focus=null,shown='',seeking=false;
function caption(time){
 const op=opAt(time),pass=passAt(time),over=ended(time),state=status(),formed=Math.round(formedAt(time)*100);
 by('net-formed').textContent=!run?'':over?ENDINGS[state][0]:'Độ hoàn thiện '+formed+'%';
 lanes.style.setProperty('--t',Math.min(1,time/total));if(!seeking)seek.value=time/total*1000;
 drawHand(time,clock);progress(time);
 const waited=op?.open&&live?Math.max(0,Date.now()/1000-op.at):0;
 const key=[run?.id,events.length,ops.indexOf(op),!!pass,over,focus,state,Math.floor(waited)].join();if(key===shown)return;shown=key;
 const who=focus??(over||!op?-1:op.role),picked=focus===null?null:events.findLast(e=>e.role===focus&&e.kind==='start');
 by('net-role').textContent=who<0?(over?'Kết thúc':run?'Chuẩn bị':'Chưa có việc'):roles[who]+(aiOf(who)?' · '+named(aiOf(who)):'');
 by('net-role').style.color=who<0?SEAL:COLORS[who];
 by('net-action').textContent=focus!==null?(picked?stateOf(focus,time,op?.role).label:'Không tham gia'):!run?'Các agent đang rảnh':over?ENDINGS[state][0]:!op?'Yêu cầu vừa đến':op.label;
 by('net-detail').textContent=focus!==null?picked?.detail||'':!run?'Gửi việc trong Chat chung để xem các agent làm thật ở đây.':over?ENDINGS[state][1]:!op?'':pass?'Chuyển sang '+roles[pass.to]:(op.it?.file?op.it.full:op.detail||'').slice(0,160)+(waited>=3?' ('+seconds(waited)+')':'');
 panels(time,who);
 seek.setAttribute('aria-valuetext',by('net-role').textContent+': '+by('net-action').textContent);
 lanes.querySelectorAll('.net-lane').forEach(l=>{const i=+l.dataset.role;l.classList.toggle('on',i===who);l.firstChild.setAttribute('aria-pressed',focus===i);});
}
function setup(){
 const held=hover;
 buildTimeline();buildStrands();buildPanels();shown='';hover=held&&nodes.find(o=>o.home===held.home&&o.kind===held.kind&&o.name===held.name)||null;by('net-tip').hidden=!hover;by('net-product').textContent=!run?'':run.squad?'Đội '+profiles[run.squad]?.[0]:made4()?'Đội '+(made4().length-2)+' agent tự chia':'Trả lời trực tiếp';
 const pc=t=>(t/total*100).toFixed(3);
 lanes.innerHTML=FLOW.map(i=>`<div class="net-lane" data-role="${i}" style="--c:${COLORS[i]}"><button type="button"><svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${i>=6&&!made4()?kidGlyph(i):GLYPHS[glyphOf(i)]}"/></svg><span></span></button><div>${ops.filter(o=>o.role===i).map(o=>`<i class="${o.event?'event':''}${o.bad?' bad':''}" style="left:${pc(o.start)}%;width:calc(${pc(o.end-o.start)}% - 2px)"></i>`).join('')}</div></div>`).join('')
 +`<div class="net-over"><svg viewBox="0 0 100 6" preserveAspectRatio="none" aria-hidden="true">${passes.map(p=>{const a=FLOW.indexOf(p.from)+.5,b=FLOW.indexOf(p.to)+.5,x0=pc(p.start),x1=pc(p.end),m=(+x0+ +x1)/2;return `<path class="${p.type==='review.rejected'||p.type==='human.required'?'bad':''}" d="M${x0} ${a}C${m} ${a} ${m} ${b} ${x1} ${b}"/>`;}).join('')}</svg><b></b></div>`;
 lanes.querySelectorAll('.net-lane').forEach(l=>{const i=+l.dataset.role;l.querySelector('span').textContent=roles[i];l.firstChild.title=roles[i];l.firstChild.onclick=()=>{focus=focus===i?null:i;dragYaw=dragPitch=0;wake();};
  l.lastChild.onclick=e=>{const r=l.lastChild.getBoundingClientRect();jump((e.clientX-r.left)/r.width*total);};});
}

/* ---------- Loop ---------- */
let time=0,clock=0,playing=false,last=0,frame=0,visible=false,slow=0;
const label=()=>{play.disabled=!run;play.textContent=playing?'Tạm dừng':live?'Theo dõi':time>=total?'Xem lại':time>0?'Tiếp tục':'Phát';};
function jump(t){time=clamp(t,0,total);focus=null;if(live&&t<end-1)playing=false;label();wake();}
function tick(now){
 frame=0;if(!visible||document.hidden){last=0;return;}
 const raw=last?(now-last)/1000:0,dt=Math.min(.05,raw);last=now;if(!reduced.matches)clock+=dt;
 // Following a live run speeds up when the real work is ahead of the drawing, and waits at its last step
 if(playing&&!seeking){time=Math.min(total,time+dt*+speed.value*(live?1+Math.max(0,end-time-2)/3:1));if(time>=total&&!live){playing=false;label();}}
 // Lower the canvas resolution on slow machines instead of dropping frames
 slow=raw>.03?slow+1:Math.max(0,slow-1);if(slow>30&&quality>.5){quality-=.25;slow=0;resize();}
 const op=opAt(time),pass=passAt(time),active=focus??(ended(time)||!op?-1:pass&&time>pass.start+lasts(pass)*.5?pass.to:op.role);
 setView((made4()||active>=6||kidsOf().some((_,k)=>busyAt(6+k,time)))&&focus===null?-1:active,dt,clock,focus===null&&!made4()?passAt(time):null);draw(time,clock,active);caption(time);
 if(!reduced.matches||playing)frame=requestAnimationFrame(tick);else last=0;
}
function wake(){if(!frame&&visible&&!document.hidden)frame=requestAnimationFrame(tick);}
function resize(){W=canvas.clientWidth;H=canvas.clientHeight;const d=Math.min(devicePixelRatio||1,2)*quality;canvas.width=Math.round(W*d);canvas.height=Math.round(H*d);}
new ResizeObserver(()=>{resize();wake();}).observe(canvas);
new IntersectionObserver(([e])=>{visible=e.isIntersecting&&canvas.clientWidth>0;if(visible)poll();wake();}).observe(host);
document.addEventListener('visibilitychange',()=>{wake();if(visible&&!document.hidden)poll();});reduced.addEventListener('change',wake);
play.onclick=()=>{if(time>=total&&!live)time=0;if(live)time=Math.max(time,end-1);focus=null;playing=!playing;label();wake();};
seek.oninput=()=>jump(seek.value/1000*total);
seek.onpointerdown=()=>{seeking=true;};
for(const type of ['pointerup','pointercancel'])addEventListener(type,()=>{seeking=false;});

/* ---------- Real runs ---------- */
let timer=0,polling=false,chosen='',follow=true;
const read=async path=>{const r=await fetch('/api/local/runs'+path,{signal:AbortSignal.timeout(6000)});if(!r.ok)throw Error(r.status);return r.json();};
function about(offline){
 by('net-about').textContent=offline?'Chưa kết nối được backend. Mở lại AI Office để xem các agent làm việc.':!run?'Chưa có lượt nào. Trong Chat chung, chọn một đội ở ô Cách làm rồi gửi việc.':live?'Đang chạy thật qua CLI trên máy này.':'Lượt chạy thật, ghi lại lúc '+new Date(run.created_at*1000).toLocaleString('vi')+'.';
}
async function poll(){
 if(polling||window.officePreview)return about(Boolean(window.officePreview));
 polling=true;clearTimeout(timer);
 try{
  const {runs}=await read('');
  const newest=runs[0]?.id;
  // A new run takes over the screen unless the user is looking at an older one
  if(!chosen||follow||!runs.some(r=>r.id===chosen))chosen=newest||'';
  const names=runs.map(r=>r.id+r.status).join();
  if(picker.dataset.names!==names){picker.dataset.names=names;picker.replaceChildren(...(runs.length?runs.map(r=>new Option((r.status==='running'?'Đang chạy: ':'')+(r.request.length>48?r.request.slice(0,47)+'…':r.request),r.id)):[new Option('Chưa có lượt nào','')]));}
  picker.value=chosen;picker.disabled=!runs.length;
  if(chosen)await load(chosen);else if(run){run=null;events=[];live=false;setup();}
  about(false);
 }catch{about(true);}
 polling=false;label();wake();
 if(visible&&!document.hidden)timer=setTimeout(poll,live?700:3000);
}
async function load(id){
 const same=run?.id===id;if(same&&!live&&run.status!=='running'){const known=picker.selectedOptions[0]?.text.startsWith('Đang chạy: ');if(!known)return;}
 const data=await read('/'+id+'?after='+(same?events.at(-1)?.id||0:0));
 const was=live;if(!same){events=[];focus=null;}
 if(same&&!data.events.length&&data.run.status===run.status)return;
 events.push(...data.events);run=data.run;live=run.status==='running';setup();
 if(!same){time=live?Math.max(0,end-1):total;playing=live;dragYaw=dragPitch=0;}
 else if(live&&!was)playing=true;
}
picker.onchange=()=>{chosen=picker.value;follow=picker.selectedIndex===0;poll();};
let drag=null;
canvas.onpointerdown=e=>{if(e.button)return;drag={x:e.clientX,y:e.clientY,yaw:dragYaw,pitch:dragPitch};canvas.setPointerCapture(e.pointerId);};
const under=e=>{const r=canvas.getBoundingClientRect(),x=e.clientX-r.left,y=e.clientY-r.top;let best=null,near=e.pointerType==='touch'?26:15;for(const q of spots){const d=Math.hypot(q.x-x,q.y-y);if(d<near){near=d;best=q.o;}}return best;};
const aim=o=>{if(o===hover)return;hover=o;canvas.classList.toggle('on-node',Boolean(o));if(!o)by('net-tip').hidden=true;wake();};
canvas.onpointerleave=()=>aim(null);
canvas.onpointermove=e=>{if(!drag){aim(under(e));return;}dragYaw=drag.yaw+(e.clientX-drag.x)*.007;dragPitch=clamp(drag.pitch+(e.clientY-drag.y)*.005,-.32,.75);wake();};
canvas.onpointerup=e=>{if(!drag)return;
 const o=under(e);if(Math.hypot(e.clientX-drag.x,e.clientY-drag.y)<5&&o){aim(o);drag=null;return;}
 if(Math.hypot(e.clientX-drag.x,e.clientY-drag.y)<5){const r=canvas.getBoundingClientRect(),x=e.clientX-r.left,y=e.clientY-r.top,hit=hits.findLast(t=>x>t.x&&x<t.x+t.w&&y>t.y&&y<t.y+t.h);focus=hit&&hit.i!==focus?hit.i:null;dragYaw=dragPitch=0;}
 drag=null;wake();};
canvas.onpointercancel=()=>{drag=null;};
canvas.addEventListener('wheel',e=>{if(!e.ctrlKey&&!e.metaKey)return;e.preventDefault();zoom=clamp(zoom*Math.exp(-e.deltaY*.001),.7,1.9);wake();},{passive:false});
setup();label();about(false);
// The chat only has a button that leads here; the way back shows for those who came from there.
const back=by('net-back');let from='chat';back.onclick=()=>window.officeShell.show(from);
document.addEventListener('office-pane',({detail})=>{if(detail!=='network')back.hidden=true;if(visible)poll();});
addEventListener('message',e=>{const chat=[...document.querySelectorAll('#chat-frame,#wb-ai iframe')].find(f=>f.src&&e.source===f.contentWindow);if(!chat||e.origin!==new URL(chat.src).origin||e.data!=='ai-office:network')return;
 follow=true;from=chat.id==='chat-frame'?'chat':'editor';window.officeShell.show('network');back.hidden=false;poll();});
})();
