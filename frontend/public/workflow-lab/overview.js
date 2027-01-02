(() => {
'use strict';
// The start page: ask something, or go on where you stopped. Technical details stay out of it unless something is wrong.
const icon=window.officeIcons.svg,by=id=>document.getElementById(id),go=name=>window.officeShell.show(name);
const el=(tag,props={},...kids)=>{const node=Object.assign(document.createElement(tag),props);node.append(...kids.filter(k=>k!=null));return node;};
by('overview').innerHTML=`<div class="home"><p id="home-trouble" role="status" hidden></p><div id="home-update" role="status" hidden></div>
<form id="home-ask"><textarea id="home-text" rows="2" maxlength="20000" aria-label="Việc cần làm" placeholder="Hôm nay bạn muốn làm gì?"></textarea><button type="submit" class="primary" title="Gửi (Enter)" aria-label="Gửi" disabled>${icon('up')}</button></form>
<div class="ov-grid"><section class="panel"><div class="card-head"><h2>Làm tiếp</h2><button type="button" data-go="chat">Tất cả</button></div><div id="home-recent"></div></section>
<section class="panel"><div class="card-head"><h2>Dự án</h2><button type="button" id="home-folder">Mở thư mục</button></div><div id="home-projects"></div></section></div>
<section class="panel"><div class="card-head"><h2>Trợ lý</h2><button type="button" data-go="settings">Kết nối</button></div><div id="home-ai"></div></section>
<section class="panel" id="home-board" hidden><div class="card-head"><h2>Công việc</h2><button type="button" data-go="board">Mở bảng</button></div><div id="ov-tasks"></div></section></div>`;
for(const b of by('overview').querySelectorAll('[data-go]'))b.onclick=()=>go(b.dataset.go);
const NAMES={claude:'Claude',gpt:'GPT',gemini:'Gemini'};
let state={};
const read=url=>fetch(url,{cache:'no-store',redirect:'error'}).then(r=>r.ok?r.json():null).catch(()=>null);
const ago=at=>{const m=Math.round((Date.now()-new Date(at))/6e4);return m<1?'vừa xong':m<60?m+' phút trước':m<1440?Math.round(m/60)+' giờ trước':m<10080?Math.round(m/1440)+' ngày trước':new Date(at).toLocaleDateString('vi-VN');};
const short=n=>n>=1e6?(n/1e6).toLocaleString('vi',{maximumFractionDigits:1})+' triệu':n>=1e3?Math.round(n/1e3).toLocaleString('vi')+' nghìn':String(n);
const row=(glyph,name,note,run,mark)=>{const b=el('button',{type:'button',className:'ov-row',onclick:run,title:name});b.innerHTML=icon(glyph);b.append(el('strong',{textContent:name}),mark?el('em',{textContent:mark}):el('small',{textContent:note}));return b;};
const empty=text=>el('p',{className:'empty-note',textContent:text});
function work(){
 const open=tasks.filter(t=>t.status!==3).sort((a,b)=>['Cao','Vừa','Thấp'].indexOf(a.priority)-['Cao','Vừa','Thấp'].indexOf(b.priority)||a.week-b.week);
 by('home-board').hidden=!open.length;
 by('ov-tasks').replaceChildren(...open.slice(0,5).map(t=>row('board',t.title,S[t.status]+' · '+fmt(t.hours)+' giờ',()=>edit(t))));
}
function recent(){
 const list=(state.status?.chat?.recent||[]).filter(s=>s.title!=='Cuộc trò chuyện mới'||s.busy||s.draft).slice(0,6);
 by('home-recent').replaceChildren(...(list.length?list.map(s=>row('chat',s.title,[s.project,ago(s.at)].filter(Boolean).join(' · '),()=>tell({type:'ai-office:open',id:s.id}),s.busy?'Đang làm':s.draft?'Chờ duyệt':'')):[empty('Các cuộc trò chuyện của bạn sẽ hiện ở đây.')]));
}
async function projects(){
 const list=await window.officeWorkbench?.projects().catch(()=>[])||[];
 const used=(state.status?.chat?.recent||[]).map(s=>s.path.toLowerCase()),rank=p=>(used.indexOf(p.path.toLowerCase())+1||99);list.sort((a,b)=>rank(a)-rank(b)); // the ones worked on lately come first
 by('home-projects').replaceChildren(...(list.length?list.slice(0,6).map(p=>row('folder',p.name.split(/[\\/]/).filter(Boolean).at(-1)||p.name,p.path,()=>window.officeWorkbench.open(p.path))):[empty('Mở một thư mục để AI đọc và sửa tệp trong đó.')]));
}
by('home-folder').onclick=()=>window.officeWorkbench.pick();
function assistants(){
 const c=state.status?.chat,logins=state.logins?.accounts||[];
 by('home-ai').replaceChildren(...Object.keys(NAMES).map(id=>{
  const login=logins.find(l=>l.id===id),has=login?.installed??c?.providers.find(p=>p.id===id)?.installed,used=c?.usage?.find(u=>u.provider===id),box=el('div',{className:'home-ai'+(has===false?' away':'')});
  box.innerHTML=window.officeMascots.svg(id);
  const ready=login?.signed_in,say=has===false?'Chưa cài':!login?has?'Đang kiểm tra…':'':ready?used?.week?'Hôm nay '+short(used.today)+' token · 7 ngày '+short(used.week):'Sẵn sàng':'Chưa đăng nhập';
  box.append(el('strong',{textContent:NAMES[id]}),el('small',{textContent:say}));
  if(has===false||login&&!ready)box.append(el('button',{type:'button',textContent:has===false?'Cài':'Đăng nhập',ariaLabel:(has===false?'Cài ':'Đăng nhập ')+NAMES[id],onclick:()=>{go('settings');by('accounts').scrollIntoView();}}));
  return box;}));
}
function services(){
 const on=state.status?.online,light=by('nav-backend');light.className=on?'on':'';light.lastChild.textContent=on?'Đang chạy':'Chưa chạy';
 const trouble=by('home-trouble');trouble.hidden=!state.status&&!state.asked||Boolean(on);trouble.textContent='Phần xử lý của AI Office chưa chạy. Hãy đóng rồi mở lại AI Office.';
}
async function refresh(){
 work();
 const status=await read('/api/local/status');
 state={...state,status,asked:true};services();recent();assistants();frame();projects();setTimeout(()=>frame(true),700);
 if(status?.chat){state.logins=await read('/api/local/cli/accounts');assistants();}
}
// A newer AI Office: a copy from git moves forward by itself, the installed app is fetched from its page
async function news(){
 const u=await read('/api/local/cli/update'),box=by('home-update');if(!u?.newer)return;box.hidden=false;
 const words=el('span',{textContent:u.page?'Có bản mới '+u.version+'.':'Có bản mới, '+u.changes+' thay đổi.'+(u.blocked?' '+u.blocked:'')});
 const get=el('button',{type:'button',className:'primary',textContent:u.page?'Tải về':'Cập nhật',onclick:async()=>{
  if(u.page){window.open(u.page,'_blank','noopener');return;}
  get.disabled=true;get.textContent='Đang cập nhật…';
  const r=await fetch('/api/local/cli/update',{method:'POST'}).catch(()=>null),d=await r?.json().catch(()=>null);
  if(r?.ok){get.remove();words.textContent='Đã cập nhật. Đóng rồi mở lại AI Office để dùng bản mới.';}else{get.disabled=false;get.textContent='Thử lại';words.textContent=d?.detail||'Chưa cập nhật được. Kiểm tra mạng rồi thử lại.';}}});
 box.replaceChildren(words,...(u.blocked?[]:[get]));
}
setTimeout(news,3000);
// Hands something to the chat page, which may still have to load
let told=null,chatReady=false;
function tell(message){told=message;go('chat');if(chatReady)hand();}
function hand(){if(told){const chat=by('chat-frame');chat.contentWindow.postMessage(told,new URL(chat.src).origin);told=null;}}
addEventListener('message',e=>{const chat=by('chat-frame');if(e.data==='ai-office:ready'&&chat.src&&e.source===chat.contentWindow&&e.origin===new URL(chat.src).origin){chatReady=true;hand();}});
const ask=by('home-text'),send=by('home-ask').querySelector('button');
ask.oninput=()=>{send.disabled=!ask.value.trim();ask.style.height='auto';ask.style.height=Math.min(ask.scrollHeight+2,260)+'px';};
ask.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();by('home-ask').requestSubmit();}};
by('home-ask').onsubmit=e=>{e.preventDefault();const text=ask.value.trim();if(!text||!state.status?.chat)return;ask.value='';ask.oninput();tell({type:'ai-office:ask',text});};
// The chat page is served by the backend, so it loads only while that is running.
let framed='';
// A moment after the start page it is fetched ahead, so the first question is not kept waiting.
function frame(ahead=false){
 const url=window.officePreview?'':state.status?.chat?state.status.chatUrl:'';
 by('chat-offline').hidden=Boolean(url);by('chat-frame').hidden=!url;
 if(url&&url!==framed&&(ahead||!by('chat-pane').hidden)){framed=url;chatReady=false;by('chat-frame').src=url;}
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
document.addEventListener('office-pane',({detail})=>{if(detail==='chat')mark(false);by('new').hidden=detail!=='board';if(detail==='overview'||detail==='chat'||!state.status)refresh();if(detail==='overview')ask.focus({preventScroll:true});});
document.addEventListener('office-tasks-changed',work);
services();
// The launcher opens #accounts when no assistant is signed in yet.
const signIn=location.hash==='#accounts',place=location.hash.slice(1);window.officeShell.show(signIn?'settings':window.officeShell.has(place)?place:'overview');if(signIn)by('accounts').scrollIntoView();
})();
