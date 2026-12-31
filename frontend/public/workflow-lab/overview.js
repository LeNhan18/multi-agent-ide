(() => {
'use strict';
// Overview: everything the workspace knows about itself, read from the same sources the other tabs use.
const {profiles}=window.officeSquads,FLOW=[4,5,0,1,2,3],icon=window.officeIcons.svg;
const by=id=>document.getElementById(id),go=name=>window.officeShell.show(name);
const el=(tag,props={},...kids)=>{const node=Object.assign(document.createElement(tag),props);node.append(...kids.filter(k=>k!=null));return node;};
by('overview').innerHTML=`<div class="ov-services" id="ov-services"></div>
<div class="ov-grid">
<section class="panel"><div class="card-head"><h2>Công việc</h2><button type="button" data-go="board">Mở bảng</button></div><div class="ov-states" id="ov-states"></div><div id="ov-tasks"></div></section>
<section class="panel"><div class="card-head"><h2>Chat chung</h2><button type="button" data-go="chat">Mở chat</button></div><div id="ov-chat"></div></section>
</div>
<section class="panel ov-agents"><div class="card-head"><h2>Đội agent</h2><label>Đội <select id="ov-squad"></select></label></div><div class="table-wrap"><table><thead><tr><th>Agent</th><th>Vai trò</th><th>Kỹ năng ngành</th><th>Model</th><th><span class="sr">Mở</span></th></tr></thead><tbody id="ov-agents"></tbody></table></div></section>`;
for(const [key,[label]] of Object.entries(profiles))by('ov-squad').add(new Option(label,key));
for(const b of by('overview').querySelectorAll('[data-go]'))b.onclick=()=>go(b.dataset.go);
const NAMES={claude:'Claude',gpt:'GPT',gemini:'Gemini',openai:'OpenAI',anthropic:'Anthropic'};
let state={},models={};
const read=url=>fetch(url,{cache:'no-store',redirect:'error'}).then(r=>r.ok?r.json():null).catch(()=>null);
function service(name,glyph,level,text,pane){
 const b=el('button',{type:'button',className:'ov-service lv-'+level,onclick:()=>go(pane)});
 b.innerHTML=icon(glyph);b.append(el('span',{},el('strong',{textContent:name}),el('small',{textContent:text})));return b;
}
function services(){
 const {status,catalog,mcp,boards}=state;
 const keys=catalog?Object.entries(catalog.connections).filter(([,c])=>c.sharedReady).map(([id])=>NAMES[id]||id):[];
 const accounts=window.officeAccounts?.choices().filter(([a])=>a.connected).length||0;
 const ready=mcp?.servers.filter(s=>s.configured)||[];
 by('ov-services').replaceChildren(
  service('Backend','server',status?.online?'ok':'off',!status?'Không kiểm tra được':status.online?'Đang chạy':'Chưa chạy','chat'),
  service('Kết nối AI','key',keys.length||accounts?'ok':'warn',[keys.join(', '),accounts?accounts+' tài khoản đã đăng nhập':''].filter(Boolean).join(' · ')||'Chưa có key ở server','settings'),
  service('Công cụ MCP','mcp',ready.length?'ok':'warn',ready.length?ready.map(s=>s.name).join(', '):'Chưa kết nối','agents'),
  service('Bàn giao agent','handoff',boards?'ok':'off',boards?'Sẵn sàng':'Chỉ có khi chạy trên máy',boards?'handoffs':'overview'));
 const light=by('nav-backend');light.className=status?.online?'on':'';light.lastChild.textContent=status?.online?'Backend đang chạy':'Backend chưa chạy';
}
function work(){
 by('ov-states').replaceChildren(...S.map((name,i)=>el('div',{className:'s'+i},el('strong',{textContent:count(tasks,i)}),el('span',{textContent:name}))));
 const open=tasks.filter(t=>t.status!==3).sort((a,b)=>['Cao','Vừa','Thấp'].indexOf(a.priority)-['Cao','Vừa','Thấp'].indexOf(b.priority)||a.week-b.week).slice(0,6);
 by('ov-tasks').replaceChildren(...(open.length?open.map(t=>{
  const b=el('button',{type:'button',className:'ov-row',onclick:()=>edit(t)});
  b.append(el('span',{className:'dot s'+t.status,title:S[t.status]}),el('strong',{textContent:t.title}),el('small',{textContent:S[t.status]+' · Ưu tiên '+t.priority.toLowerCase()+' · '+fmt(t.hours)+' giờ'}));return b;
 }):[el('p',{className:'empty-note',textContent:tasks.length?'Mọi công việc đã hoàn tất.':'Chưa có công việc. Bấm Công việc mới để bắt đầu.'})]));
}
const assistants=list=>el('div',{className:'ov-assistants'},...list.map(p=>{
 const box=el('div',{className:p.installed===false?'away':''});box.innerHTML=window.officeMascots.svg(p.id);
 box.append(el('strong',{textContent:NAMES[p.id]||p.id}));if('installed' in p)box.append(el('small',{textContent:p.installed?'Đã cài CLI':'Chưa cài CLI'}));return box;}));
function chat(){
 const c=state.status?.chat;
 if(!c){by('ov-chat').replaceChildren(assistants(['claude','gpt','gemini'].map(id=>({id}))),el('p',{className:'empty-note',textContent:state.status?.online?'Backend này chưa có Chat chung.':'Mở lại AI Office để bật Chat chung cho Claude, GPT và Gemini.'}));return;}
 by('ov-chat').replaceChildren(
  el('div',{className:'ov-states'},...[[c.sessions,'Cuộc trò chuyện'],[c.memories,'Mục nhớ'],[c.skills,'Kỹ năng đang bật']].map(([n,t])=>el('div',{},el('strong',{textContent:n}),el('span',{textContent:t})))),
  assistants(c.providers));
}
function agents(){
 const squad=by('ov-squad').value;
 by('ov-agents').replaceChildren(...FLOW.map(role=>{
  const name=el('td',{});name.innerHTML=icon(window.officeIcons.roleNames[role]);name.append(profiles[squad][2][role]);
  const chosen=window.officeModelSettings.get({squad,role}).model;
  const open=el('button',{type:'button',textContent:'Cấu hình',ariaLabel:'Cấu hình '+profiles[squad][2][role],onclick:()=>{window.officeAgents.select(squad,role);go('agents');}});
  return el('tr',{},name,el('td',{textContent:window.officeSquads.slots[role]}),el('td',{textContent:window.officePolicies[squad][role].specialty}),el('td',{textContent:models[chosen]?.[1]||chosen}),el('td',{},open));
 }));
}
by('ov-squad').onchange=agents;
async function refresh(){
 work();agents();
 const [status,catalog,mcp,boards]=await Promise.all([read('/api/local/status'),read('/api/ai/catalog?squad=general&role=0'),read('/api/mcp/servers?squad=general&role=0'),read('/api/local/handoffs'),window.officeAccounts?.ready]);
 state={status,catalog,mcp,boards};models=catalog?.models||{};
 services();chat();agents();frame();
}
// The chat page is served by the backend, so it loads only while that is running.
let framed='';
function frame(){
 const url=window.officePreview?'':state.status?.chat?state.status.chatUrl:'';
 by('chat-offline').hidden=Boolean(url);by('chat-frame').hidden=!url;
 if(url&&url!==framed&&!by('chat-pane').hidden){framed=url;by('chat-frame').src=url;}
}
by('chat-retry').onclick=refresh;
// Tells the user when the assistants finish while they are in another window or on another page.
const bell=by('notify'),bellState=()=>{bell.hidden=!('Notification' in window)||Notification.permission!=='default';};
bell.onclick=async()=>{await Notification.requestPermission();bellState();};bellState();
const mark=on=>{document.querySelector('.ide-nav [data-ide="chat"]').classList.toggle('news',on);document.title=(on?'● ':'')+document.title.replace(/^● /,'');};
addEventListener('message',e=>{
 const chat=by('chat-frame');if(e.data?.type!=='ai-office:done'||!chat.src||e.source!==chat.contentWindow||e.origin!==new URL(chat.src).origin)return;
 const seen=!document.hidden&&document.hasFocus();if(seen&&chat.getClientRects().length)return;
 mark(true);if(seen||!('Notification' in window)||Notification.permission!=='granted')return;
 const note=new Notification(String(e.data.title).slice(0,80)||'AI Office',{body:String(e.data.text).slice(0,200),tag:'ai-office',renotify:true});
 note.onclick=()=>{focus();if(!chat.getClientRects().length)go('chat');note.close();};
});
// The name of the open chat stands on top of the chat page
let talk='';const nameTalk=()=>{if(talk&&document.body.classList.contains('chat-mode'))by('page-title').textContent=talk;};
addEventListener('message',e=>{const chat=by('chat-frame');if(e.data?.type==='ai-office:title'&&chat.src&&e.source===chat.contentWindow&&e.origin===new URL(chat.src).origin){talk=String(e.data.title).slice(0,120);nameTalk();}});
document.addEventListener('office-pane',nameTalk);
// Reviewing changes needs the whole window, also when the chat is a column beside the code
addEventListener('message',e=>{
 if(e.data?.type!=='ai-office:full')return;
 for(const chat of document.querySelectorAll('#chat-frame,#wb-ai iframe'))if(chat.src&&e.source===chat.contentWindow&&e.origin===new URL(chat.src).origin){chat.classList.toggle('full',e.data.on===true);if(e.data.on===true)e.source.postMessage({type:'ai-office:edges',right:window.windowInset?.()||0,left:window.windowLeft?.()||0},e.origin);}
});
addEventListener('focus',()=>{if(by('chat-frame').getClientRects().length)mark(false);});
by('chat-mascots').innerHTML=['claude','gpt','gemini'].map(window.officeMascots.svg).join('');
document.addEventListener('office-pane',({detail})=>{if(detail==='chat')mark(false);if(detail==='overview'||detail==='chat'||!state.status)refresh();});
document.addEventListener('office-tasks-changed',work);
services();chat();
// The launcher opens #accounts when no assistant is signed in yet.
const signIn=location.hash==='#accounts',place=location.hash.slice(1);window.officeShell.show(signIn?'settings':window.officeShell.has(place)?place:'overview');if(signIn)by('accounts').scrollIntoView();
})();
