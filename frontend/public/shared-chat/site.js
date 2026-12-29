// The page an AI has open in its browser, shown live beside the talk. The user can press, scroll and type in it as well.
(()=>{
const S={chat:'',n:0,at:null,run:0,closed:new Set(),mark:0,typed:''};
const say=t=>{$('site-note').textContent=t||''};
const base=()=>'/sessions/'+S.chat+'/site';
const slim=()=>document.documentElement.classList.contains('slim');
const isOpen=()=>document.body.classList.contains('site');

function open(on){
  document.body.classList.toggle('site',on);$('site').hidden=!on;
  if(slim()&&window.parent!==window)window.parent.postMessage({type:'ai-office:full',on},'*');
  if(on){S.closed.delete(S.chat);fit();watch()}else S.run++;
}
// The page takes the shape of this panel, so it fills it and stays readable
let fitting=0;
const fit=()=>{clearTimeout(fitting);fitting=setTimeout(()=>{const box=$('site-body');if(!isOpen()||S.at?.shown||box.clientWidth<100)return;
  const w=box.clientWidth-22,h=box.clientHeight-22,wide=Math.max(900,Math.min(1600,w));act('size',{width:Math.round(wide),height:Math.round(Math.max(500,Math.min(1600,wide*h/w)))})},250)};
addEventListener('resize',fit);
function paint(p){
  if(S.at?.shown&&!p.shown)setTimeout(fit);
  S.at=p;$('site-title').textContent=p.title||p.url;if(document.activeElement!==$('site-url'))$('site-url').value=p.url;
  $('site-window').textContent=p.shown?'Cất cửa sổ riêng':'Mở cửa sổ riêng';
  if(p.image){S.n=p.n;$('site-img').src='data:image/jpeg;base64,'+p.image;$('site-wait').hidden=true}
  if(p.mark&&p.mark.id!==S.mark){S.mark=p.mark.id;const dot=$('site-dot');dot.style.left=p.mark.x*100+'%';dot.style.top=p.mark.y*100+'%';dot.hidden=false;dot.classList.remove('hit');void dot.offsetWidth;dot.classList.add('hit')}
}
// One question at a time; the backend answers when the picture changed, or after a few seconds
async function watch(){
  const mine=++S.run;let bad=0;
  while(mine===S.run&&isOpen()){
    if(document.hidden||!$('site-body').clientWidth){await new Promise(r=>setTimeout(r,600));continue}
    const chat=S.chat;
    try{const p=await api(base()+'?after='+S.n);bad=0;
      if(mine!==S.run||chat!==S.chat)return;
      if(!p){open(false);return}
      paint(p);if(p.image)await new Promise(r=>setTimeout(r,90))} // about eight pictures a second are enough
    catch{if(++bad>4){if(mine===S.run)say('Mất kết nối tới trang. Đóng khung rồi mở lại.');return}await new Promise(r=>setTimeout(r,1000))}
  }
}
// What the user does goes out in order
let line=Promise.resolve();
const act=(kind,more={})=>line=line.then(async()=>{try{const r=await api(base(),'POST',{kind,...more});say(r.note)}catch(e){say(e.message)}});
const spot=e=>{const b=$('site-img').getBoundingClientRect(),c=v=>Math.min(1,Math.max(0,v));return {x:c((e.clientX-b.left)/b.width),y:c((e.clientY-b.top)/b.height)}};

window.drawSite=view=>{
  const id=view.session.id;
  if(id!==S.chat){S.run++;S.chat=id;S.n=0;S.at=null;S.mark=0;say('');$('site-img').removeAttribute('src');$('site-wait').hidden=false;$('site-dot').hidden=true;if(isOpen()){if(view.site){fit();watch()}else open(false)}}
  const working=view.waiting.length>0,step=Object.values(view.doings||{}).map(d=>d.steps?.at(-1)).filter(Boolean).at(-1);
  if(!view.site){if(isOpen())open(false)}
  else if(!isOpen()&&!S.closed.has(id)&&!slim()&&innerWidth>900)open(true);
  let host='';try{host=new URL(view.site).hostname}catch{}
  $('site-row').hidden=!view.site||isOpen();$('site-host').textContent=host;
  $('site-doing').textContent=working&&step?step.filter(Boolean).join(': '):working?'AI đang làm…':'Bạn bấm, cuộn và gõ được ngay trong khung này.';
  $('site').classList.toggle('working',working);
};
$('site-open').onclick=()=>{open(true);refresh()};
$('site-hide').onclick=()=>{S.closed.add(S.chat);open(false);refresh()};
$('site-end').onclick=async()=>{await act('close');open(false);refresh()};
$('site-back').onclick=()=>act('back');$('site-reload').onclick=()=>act('reload');$('site-window').onclick=()=>act('window');
$('site-go').onsubmit=e=>{e.preventDefault();const url=$('site-url').value.trim();if(url){$('site-url').blur();act('go',{text:url})}};

const keys=$('site-keys');
$('site-stage').onclick=e=>{if(!S.at)return;S.typed=keys.value='';keys.focus({preventScroll:true});act('click',spot(e))};
let turn=0,due=0;
$('site-stage').addEventListener('wheel',e=>{if(!S.at||e.ctrlKey)return;e.preventDefault();turn+=e.deltaY*(e.deltaMode?32:1);const at=spot(e);if(!due)due=setTimeout(()=>{due=0;const y2=Math.max(-5000,Math.min(5000,turn));turn=0;act('scroll',{...at,y2})},90)},{passive:false});
// Typing goes through a hidden field, so Vietnamese input methods work: whatever they change there is repeated on the page
const catchUp=()=>{const now=keys.value;let same=0;while(same<now.length&&same<S.typed.length&&now[same]===S.typed[same])same++;
  for(let n=S.typed.length-same;n>0;n--)act('key',{text:'Backspace'});
  if(now.length>same)act('text',{text:now.slice(same,same+5000)});S.typed=now};
keys.oninput=e=>{if(!e.isComposing)catchUp()};keys.addEventListener('compositionend',catchUp);
const PASS=new Set(['Enter','Tab','Escape','Delete','ArrowUp','ArrowDown','ArrowLeft','ArrowRight','PageUp','PageDown','Home','End']);
keys.onkeydown=e=>{if(e.isComposing)return;const all=(e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='a';
  if(all||PASS.has(e.key)&&!e.ctrlKey&&!e.altKey&&!e.metaKey||e.key==='Backspace'&&!keys.value){e.preventDefault();e.stopPropagation();S.typed=keys.value='';act('key',{text:all?'Control+a':e.key})}};
keys.onfocus=()=>$('site-stage').classList.add('typing');keys.onblur=()=>$('site-stage').classList.remove('typing');
})();
