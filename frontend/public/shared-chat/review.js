// Reviewing what an AI changed, the way a code editor does it: the files on the left, the code on the right.
// Everything shown stays unless it is taken back; a block or a file is taken back with one button beside it.
// index.html loads this first; its helpers ($, el, api, guard, saved, keep) exist by the time these functions run.
const {sumUp,drawChanges}=(()=>{
let changes=null,shown='',editors=null,solo=null,loadingEditor=null,view2=null,hunk=0,sides={},off=new Set(),saving=null,saveSoon=0,opening=0,summed='';
const VENDOR='/chat/vendor/monaco/vs';
const changeGuard=fn=>async(...a)=>{$('changes-status').textContent='';$('apply').disabled=true;try{return await fn(...a)}catch(e){$('changes-status').textContent=e instanceof TypeError?'Mất kết nối tới backend.':e.message}finally{countFiles()}};
const tally=([add,cut])=>[el('i',{textContent:'+'+add}),el('i',{textContent:'−'+cut})];
const total=d=>d.files.reduce(([a,c],f)=>[a+(d.counts[f]?.[0]||0),c+(d.counts[f]?.[1]||0)],[0,0]);
const base=f=>f.split('/').at(-1);
// The dialog may close, and its list go, while a file is still loading
const kindOf=f=>!changes?['M','Đã sửa']:changes.added.includes(f)?['A','Tệp mới']:changes.deleted.includes(f)?['D','Bị xóa']:changes.ignored.includes(f)?['I','.gitignore bỏ qua, chỉ chép vào thư mục']:['M','Đã sửa'];
const chosenFiles=()=>changes?changes.files.filter(f=>!off.has(f)):[];

// The line above the composer: which files, how much
async function sumUp(view){
  const key=view.session.id+':'+(view.messages.at(-1)?.id??0);if(key===summed)return;summed=key;
  try{const d=await api('/sessions/'+view.session.id+'/draft');if(!d||summed!==key)return;
    $('review-sum').replaceChildren(d.files.length+' tệp chờ duyệt ',el('span',{className:'tally'},...tally(total(d))));
    $('review-files').replaceChildren(...d.files.slice(0,6).map(f=>el('button',{type:'button',title:f,onclick:guard(()=>drawChanges(f))},el('span',{textContent:base(f)}),el('span',{className:'tally'},...tally(d.counts[f]||[0,0])))))}
  catch{summed=''}
}

/* ---------- The editor ---------- */
const script=src=>new Promise((ok,no)=>document.head.append(el('script',{src,onload:ok,onerror:()=>no(Error('Không tải được trình so sánh.'))})));
const darkNow=()=>document.documentElement.classList.contains('dark')||!document.documentElement.classList.contains('light')&&matchMedia('(prefers-color-scheme:dark)').matches;
function editor(){
  return loadingEditor??=(async()=>{
    await script(VENDOR+'/loader.js');window.require.config({paths:{vs:VENDOR}});
    await new Promise((ok,no)=>window.require(['vs/editor/editor.main'],ok,no));
    const m=window.monaco;
    for(const lang of [m.languages.typescript.typescriptDefaults,m.languages.typescript.javascriptDefaults])lang.setDiagnosticsOptions({noSemanticValidation:true,noSyntaxValidation:true,noSuggestionDiagnostics:true});
    m.editor.defineTheme('review',{base:'vs',inherit:true,rules:[],colors:{'editor.background':'#ffffff','diffEditor.insertedLineBackground':'#2da44e1c','diffEditor.insertedTextBackground':'#2da44e3d','diffEditor.removedLineBackground':'#d1242f17','diffEditor.removedTextBackground':'#d1242f38','diffEditor.diagonalFill':'#e6eaf0'}});
    m.editor.defineTheme('review-dark',{base:'vs-dark',inherit:true,rules:[],colors:{'editor.background':'#181b20','diffEditor.insertedLineBackground':'#2ea04326','diffEditor.insertedTextBackground':'#2ea0434d','diffEditor.removedLineBackground':'#f8514920','diffEditor.removedTextBackground':'#f8514945','diffEditor.diagonalFill':'#2a3038'}});
    const look={automaticLayout:true,fontFamily:'Consolas,"Cascadia Code",ui-monospace,Menlo,monospace',fontSize:13,lineHeight:20,scrollBeyondLastLine:false,smoothScrolling:true,padding:{top:8,bottom:40},fixedOverflowWidgets:true,
      quickSuggestions:false,glyphMargin:false,lineNumbersMinChars:4,minimap:{enabled:false},stickyScroll:{enabled:false},unicodeHighlight:{ambiguousCharacters:false},renderLineHighlight:'none',scrollbar:{verticalScrollbarSize:11,horizontalScrollbarSize:11}};
    editors=m.editor.createDiffEditor($('monaco'),{...look,originalEditable:false,renderSideBySide:wide(),renderIndicators:true,renderMarginRevertIcon:false,ignoreTrimWhitespace:false,diffWordWrap:'off',experimental:{useVersion2:true,collapseUnchangedRegions:true}});
    solo=m.editor.create($('solo'),{...look,model:null}); // a new or deleted file has one version only: plain code instead of a wall of green
    const inner=editors.getModifiedEditor();
    for(const e of [inner,solo])e.onDidChangeModelContent(x=>{if(!view2||x.isFlush)return;view2.dirty=true;if(e===inner)compared(false);clearTimeout(saveSoon);saveSoon=setTimeout(()=>save().catch(tell),700)});
    inner.onMouseDown(e=>{const n=e.target.position?.lineNumber,i=blocks2().findIndex(c=>n>=c.modifiedStartLineNumber&&n<=Math.max(c.modifiedEndLineNumber,c.modifiedStartLineNumber));if(i>=0&&i!==hunk){hunk=i;markHunk(false)}});
    inner.onDidScrollChange(place);inner.onDidLayoutChange(place);inner.onDidContentSizeChange(place);editors.onDidUpdateDiff(()=>{place();if(view2?.pair)markHunk(false)});
    for(const [key,fn] of [[m.KeyCode.F7,()=>step(1).catch(tell)],[m.KeyMod.Shift|m.KeyCode.F7,()=>step(-1).catch(tell)],[m.KeyMod.CtrlCmd|m.KeyCode.Enter,()=>$('apply').click()]])for(const e of [inner,editors.getOriginalEditor(),solo])e.addCommand(key,fn);
  })().catch(e=>{loadingEditor=null;throw e});
}
const wide=()=>saved('review-wide')!==false&&innerWidth>760;
const tell=e=>{$('changes-status').textContent=e instanceof TypeError?'Mất kết nối tới backend.':e.message};
const blocks2=()=>view2?.pair&&editors.getLineChanges()||[];
const UNDO='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 7L4.500 11.500 9 16M5 11.500h9a5 5 0 0 1 0 10h-2"/></svg>';
// One button at the first line of every change, which follows the code while it scrolls
function place(){
  const box=$('hunks'),list=view2?.editable?blocks2():[],inner=editors?.getModifiedEditor();
  while(box.children.length>list.length)box.lastChild.remove();
  while(box.children.length<list.length){const b=el('button',{type:'button',title:'Hoàn tác đoạn này',ariaLabel:'Hoàn tác đoạn này',onclick:()=>{const i=[...box.children].indexOf(b),c=blocks2()[i];if(c){hunk=i;undoHunk(c)}}});b.innerHTML=UNDO;b.append(el('span',{textContent:'Hoàn tác'}));box.append(b)}
  const top=list.length?inner.getScrollTop():0,high=box.clientHeight;let last=-99;
  list.forEach((c,i)=>{const b=box.children[i];let y=inner.getTopForLineNumber(Math.max(1,c.modifiedStartLineNumber))-top-1+(c.modifiedEndLineNumber||!c.modifiedStartLineNumber?0:20);if(y<last+24)y=last+24;last=y;b.style.top=y+'px';b.style.visibility=y<-22||y>high?'hidden':'';b.classList.toggle('on',i===hunk)});
}

// The comparison runs in a worker and this editor does not say when it is done
let asking=0;
function compared(go,last=false){
  const mine=++asking,v=view2;let left=60;
  const look=()=>{if(mine!==asking||v!==view2)return;const list=editors.getLineChanges();if(!list&&left--)return setTimeout(look,60);if(last)hunk=(list?.length||1)-1;markHunk(go)};
  setTimeout(look,go?30:260);
}
function markHunk(go){
  const list=blocks2(),inner=editors?.getModifiedEditor();
  hunk=Math.max(0,Math.min(hunk,list.length-1));
  $('change-at').textContent=!view2?.models?'':!view2.pair?kindOf(view2.path)[1]:list.length?(hunk+1)+' / '+list.length:'Không còn khác biệt';
  $('change-prev').disabled=$('change-next').disabled=list.length<2&&(changes?.files.length||0)<2;
  const c=list[hunk];if(c&&go){const line=Math.max(1,c.modifiedStartLineNumber);inner.setPosition({lineNumber:line,column:1});inner.revealLineInCenter(line)}
  place();
}
function undoHunk(c){
  const [old,now]=view2.models,before=old.getLinesContent(),lines=now.getLinesContent();
  // An end of 0 means that side has no lines here; its start is then the line before
  const from=c.modifiedEndLineNumber?c.modifiedStartLineNumber-1:c.modifiedStartLineNumber,cut=c.modifiedEndLineNumber?c.modifiedEndLineNumber-c.modifiedStartLineNumber+1:0;
  const back=c.originalEndLineNumber?before.slice(c.originalStartLineNumber-1,c.originalEndLineNumber):[];
  lines.splice(from,cut,...back);
  now.pushStackElement();now.pushEditOperations([],[{range:now.getFullModelRange(),text:lines.join(now.getEOL())}],()=>null);now.pushStackElement();
}
async function step(by){
  const list=blocks2(),next=hunk+by;
  if(list[next]){hunk=next;return markHunk(true)}
  const files=changes.files,at=files.indexOf(shown)+by;
  if(files[at]){await openFile(files[at],by<0)}else $('changes-status').textContent=by>0?'Đã xem hết.':'Đây là thay đổi đầu tiên.';
}
function save(){
  clearTimeout(saveSoon);if(!view2?.dirty)return saving||Promise.resolve();
  const v=view2;
  return saving=(saving||Promise.resolve()).catch(()=>{}).then(async()=>{
    if(!v.dirty||v.models[1].isDisposed())return;v.dirty=false;
    try{v.hash=(await api('/sessions/'+v.session+'/draft/file','PUT',{path:v.path,text:v.models[1].getValue(),hash:v.hash})).hash}catch(e){v.dirty=true;throw e}
    const d=await api('/sessions/'+v.session+'/draft');if(changes&&d&&current===v.session){for(const f of changes.files)changes.counts[f]=d.counts[f]||[0,0];drawList()}
    $('changes-status').textContent='Đã lưu vào bản nháp'});
}

/* ---------- One file ---------- */
const diffLines=text=>{const l=text.replace(/\n$/,'').split('\n'),at=l.findIndex(x=>x.startsWith('@@'));return at<0?l.filter(x=>/^(Binary |old mode|new mode)/.test(x)):l.slice(at)};
function showPlain(f,why){
  $('monaco').hidden=$('solo').hidden=true;$('diff').hidden=false;const lines=diffLines(changes.diffs[f]||'').filter(l=>!l.startsWith('Binary '));
  $('diff').replaceChildren(...(why?[el('p',{textContent:why})]:[]),...lines.map(l=>el('span',{textContent:l||' ',className:l.startsWith('@@')?'head':l[0]==='+'?'add':l[0]==='-'?'cut':''})),...(lines.length||why?[]:[el('p',{textContent:'Tệp này không phải văn bản nên không so sánh được từng dòng.'})]));
  $('diff').scrollTop=0;$('change-at').textContent='';
}
async function openFile(f,last=false){
  const mine=++opening;await save();if(mine!==opening)return;
  shown=f;hunk=0;drawList();const [k]=kindOf(f),parts=f.split('/');
  $('change-kind').className='kind '+k;$('change-kind').textContent=k==='I'?'?':k;
  $('change-path').replaceChildren(...parts.slice(0,-1).flatMap(p=>[p,el('i',{textContent:'›'})]),el('b',{textContent:parts.at(-1)}));$('change-path').title=f;
  const old=view2;view2=null;place();
  let file,why='';
  try{[file]=await Promise.all([api('/sessions/'+current+'/draft/file?path='+encodeURIComponent(f)),editor()])}catch(e){why=e.message||'Không tải được trình so sánh.'}
  if(mine!==opening)return;
  if(!file||why||!file.shown){editors?.setModel(null);solo?.setModel(null);old?.models?.forEach(m=>m.dispose());return showPlain(f,why)}
  const pair='MI'.includes(k)&&file.before!=='';
  $('diff').hidden=true;$('monaco').hidden=!pair;$('solo').hidden=pair;$('solo').className=k==='D'?'D':'A';
  const m=window.monaco,make=(text,side)=>m.editor.createModel(text,undefined,m.Uri.from({scheme:'review',path:'/'+f,query:side+mine}));
  const models=[make(file.before,'a'),make(file.after,'b')];view2={path:f,session:current,hash:file.hash,editable:file.editable&&k!=='D',models,pair,dirty:false};
  m.editor.setTheme(darkNow()?'review-dark':'review');
  if(!pair){editors.setModel(null);solo.updateOptions({readOnly:!view2.editable});solo.setModel(models[k==='D'?0:1]);old?.models?.forEach(x=>x.dispose());return markHunk(false)}
  solo.setModel(null);editors.updateOptions({readOnly:!file.editable,renderSideBySide:wide()});
  editors.setModel({original:models[0],modified:models[1]});old?.models?.forEach(x=>x.dispose());
  compared(true,last);
}

/* ---------- The list of files ---------- */
function countFiles(){
  const n=chosenFiles().length,all=changes?.files.length||0;
  $('apply').textContent=n===all?'Áp dụng':'Áp dụng '+n+' / '+all+' tệp';$('apply').disabled=!n;$('apply').title=(changes?.git?'Tạo một commit trên nhánh hiện tại, không push':'Chép vào thư mục của bạn')+' (Ctrl+Enter)';
  $('pick-every').checked=n===all;$('pick-every').indeterminate=n>0&&n<all;$('files-count').textContent=all+' tệp';$('change-list').classList.toggle('picking',n<all);
}
function drawList(){
  $('changes-sum').replaceChildren(...tally(total(changes)));
  const held=$('change-list').contains(document.activeElement)||document.activeElement===document.body; // the rows are made anew: the keyboard stays where it was
  $('change-list').replaceChildren(...changes.files.map(f=>{const [k,say]=kindOf(f),dir=f.split('/').slice(0,-1).join('/');
    const box=el('input',{type:'checkbox',checked:!off.has(f),title:'Có áp dụng tệp này không',ariaLabel:'Áp dụng '+f,onchange:()=>{box.checked?off.delete(f):off.add(f);row.classList.toggle('off',!box.checked);countFiles()}});
    const drop=iconButton('undo','Hoàn tác cả tệp',e=>{e.stopPropagation();if(!drop.classList.contains('sure')){drop.classList.add('sure');drop.title='Bấm lần nữa để hoàn tác cả tệp';$('changes-status').textContent='Bấm lần nữa để hoàn tác '+base(f)+'.';setTimeout(()=>{drop.classList.remove('sure');drop.title='Hoàn tác cả tệp'},3500);return}dropFile(f)},'ico');
    const row=el('div',{className:'cf'+(f===shown?' on':'')+(off.has(f)?' off':''),onclick:e=>{if(e.target!==box)openFile(f).catch(tell)}},box,
      el('button',{type:'button',className:'name',title:f+' · '+say},el('span',{textContent:base(f)}),...(dir?[el('small',{textContent:dir})]:[])),
      el('span',{className:'tally'},...tally(changes.counts[f]||[0,0])),drop,el('span',{className:'kind '+k,title:say,textContent:k==='I'?'?':k}));
    return row}));
  if(held)$('change-list').querySelector('.on .name')?.focus();
  countFiles();
}
const dropFile=f=>changeGuard(async()=>{const at=changes.files.indexOf(f),next=f===shown?changes.files[at+1]||changes.files[at-1]:shown;await save();await api('/sessions/'+current+'/draft/drop','POST',{files:[f]});await drawChanges(next)})();
async function drawChanges(want){
  const d=await api('/sessions/'+current+'/draft');summed='';
  if(!d){changes=null;$('changes').close();await refresh();return}
  changes=d;off=new Set([...off].filter(f=>d.files.includes(f)));sides={};$('sides').replaceChildren();$('changes-status').textContent=d.cut?'Phần xem trước đã cắt bớt.':'';
  if(!$('changes').open){off.clear();grow(true);$('changes').showModal()}
  await openFile(d.files.includes(want)?want:d.files.includes(shown)?shown:d.files[0]);
}
// Inside the editor page the chat is a narrow column; the page around it lets it fill the window meanwhile
const grow=on=>{if(window.parent!==window)window.parent.postMessage({type:'ai-office:full',on},'*')};

// Git and ignored files are checked one after the other, so earlier answers are kept and sent again.
const chosenSides=()=>sides={...sides,...Object.fromEntries([...$('sides').querySelectorAll('select')].map(x=>[x.dataset.file,x.value]))};
const pickAll=value=>$('sides').querySelectorAll('select').forEach(x=>{x.value=value});
document.addEventListener('DOMContentLoaded',()=>{
  $('review-open').onclick=guard(()=>drawChanges());
  $('pick-every').onchange=()=>{off=new Set($('pick-every').checked?[]:changes.files);drawList()};
  $('change-prev').onclick=()=>step(-1).catch(tell);$('change-next').onclick=()=>step(1).catch(tell);
  const split=()=>{if(view2?.pair)editors.updateOptions({renderSideBySide:wide()})};addEventListener('resize',split);
  $('changes-more').onclick=()=>popMenu($('changes-more'),[
    ['Xem hai cột',()=>{keep('review-wide',!wide());split();setTimeout(()=>markHunk(true),200)},{on:wide()}],null,
    ['Nhờ AI sửa tiếp',changeGuard(async()=>{await save();const files=chosenFiles(),all=changes.files.length;$('changes').close();$('text').value=(files.length&&files.length<all?'Sửa tiếp trong bản nháp, ở '+files.join(', ')+': ':'Sửa tiếp trong bản nháp: ');setTimeout(()=>{$('text').focus();$('text').setSelectionRange(1e6,1e6)},50)})],
    ['Bỏ mọi thay đổi',changeGuard(async()=>{clearTimeout(saveSoon);if(view2)view2.dirty=false;await api('/sessions/'+current+'/draft','DELETE');changes=null;$('changes').close();await refresh()}),{bad:true,sure:'Bấm lần nữa để bỏ hết'}]]);
  $('changes-close').onclick=()=>$('changes').close();
  $('changes').addEventListener('close',()=>{grow(false);save().then(()=>refresh()).catch(e=>{$('status').textContent=e.message})});
  $('changes').addEventListener('keydown',e=>{if((e.key==='ArrowDown'||e.key==='ArrowUp')&&$('change-list').contains(e.target)){e.preventDefault();const f=changes.files[changes.files.indexOf(shown)+(e.key==='ArrowDown'?1:-1)];if(f)openFile(f).catch(tell)}else if(e.key==='F7'){e.preventDefault();step(e.shiftKey?-1:1).catch(tell)}else if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)){e.preventDefault();$('apply').click()}});
  $('apply').onclick=changeGuard(async()=>{await save();const some=chosenFiles().length<changes.files.length,r=await api('/sessions/'+current+'/draft/apply','POST',{choices:chosenSides(),...(some?{only:chosenFiles()}:{})});
    if(r.conflicts.length){$('sides').replaceChildren(el('p',{className:'hint',textContent:'Bạn và AI cùng sửa những tệp này. Chọn bản muốn giữ cho từng tệp rồi bấm Áp dụng lần nữa. Các tệp khác vẫn được gộp bình thường.'}),
        ...(r.conflicts.length>1?[el('div',{className:'row',style:'padding:0'},el('button',{type:'button',textContent:'Giữ hết bản của tôi',onclick:()=>pickAll('mine')}),el('button',{type:'button',textContent:'Lấy hết bản của AI',onclick:()=>pickAll('draft')}))]:[]),
        ...r.conflicts.map(f=>{const pick=el('select',{ariaLabel:'Bản muốn giữ cho '+f},el('option',{value:'mine',textContent:'Giữ bản của tôi'}),el('option',{value:'draft',textContent:'Lấy bản của AI'}));pick.dataset.file=f;return el('label',{style:'display:flex;gap:10px;align-items:center'},el('span',{className:'grow',textContent:f}),pick)}));
      $('changes-status').textContent='Chưa áp dụng gì. Hãy chọn ở trên.';return}
    if(view2)view2.dirty=false;await refresh();await drawChanges();$('status').textContent=$('changes-status').textContent='Đã áp dụng '+r.files.length+' tệp vào thư mục.'+(r.joined?.length?' '+r.joined.length+' tệp bạn đang sửa dở có cả phần của bạn lẫn của AI, và vẫn chưa commit.':'')});
});
return {sumUp,drawChanges};
})();
