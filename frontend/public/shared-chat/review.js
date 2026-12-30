// Reviewing what an AI changed, the way a code editor does it: every file with both versions side by side,
// each changed block kept or taken back by itself, and the new version open for corrections before it is applied.
// index.html loads this first; its helpers ($, el, api, guard, saved, keep) exist by the time these functions run.
const {sumUp,drawChanges}=(()=>{
let changes=null,shown='',editors=null,loadingEditor=null,view2=null,hunk=0,sides={},off=new Set(),saving=null,saveSoon=0,opening=0,summed='';
const VENDOR='/chat/vendor/monaco/vs';
const changeGuard=fn=>async(...a)=>{$('changes-status').textContent='';$('apply').disabled=$('discard').disabled=true;try{return await fn(...a)}catch(e){$('changes-status').textContent=e instanceof TypeError?'Mất kết nối tới backend.':e.message}finally{countFiles();$('discard').disabled=false}};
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
    editors=m.editor.createDiffEditor($('monaco'),{automaticLayout:true,originalEditable:false,fontFamily:'Consolas,"Cascadia Code",ui-monospace,Menlo,monospace',fontSize:13,scrollBeyondLastLine:false,smoothScrolling:true,padding:{top:8,bottom:40},fixedOverflowWidgets:true,
      renderSideBySide:wide(),renderIndicators:true,renderMarginRevertIcon:false,ignoreTrimWhitespace:false,quickSuggestions:false,glyphMargin:false,lineNumbersMinChars:4,minimap:{enabled:false},diffWordWrap:'off',stickyScroll:{enabled:false},unicodeHighlight:{ambiguousCharacters:false},experimental:{useVersion2:true,collapseUnchangedRegions:true}});
    editors.getModifiedEditor().onDidChangeModelContent(e=>{if(!view2||e.isFlush)return;view2.dirty=true;compared(false);clearTimeout(saveSoon);saveSoon=setTimeout(()=>save().catch(tell),700)});
    editors.getModifiedEditor().onMouseDown(e=>{const n=e.target.position?.lineNumber,i=blocks2().findIndex(c=>n>=c.modifiedStartLineNumber&&n<=Math.max(c.modifiedEndLineNumber,c.modifiedStartLineNumber));if(i>=0&&i!==hunk){hunk=i;markHunk(false)}});
    for(const [key,fn] of [[m.KeyCode.F7,()=>step(1)],[m.KeyMod.Shift|m.KeyCode.F7,()=>step(-1)],[m.KeyMod.CtrlCmd|m.KeyCode.Enter,()=>$('apply').click()]])for(const e of [editors.getModifiedEditor(),editors.getOriginalEditor()])e.addCommand(key,fn);
  })().catch(e=>{loadingEditor=null;throw e});
}
const wide=()=>saved('review-wide')!==false&&innerWidth>760;
const tell=e=>{$('changes-status').textContent=e instanceof TypeError?'Mất kết nối tới backend.':e.message};
const blocks2=()=>view2?.models&&editors.getLineChanges()||[];

// The comparison runs in a worker and this editor does not say when it is done
let asking=0;
function compared(go,last=false){
  const mine=++asking,v=view2;let left=60;
  const look=()=>{if(mine!==asking||v!==view2)return;const list=editors.getLineChanges();if(!list&&left--)return setTimeout(look,60);if(last)hunk=(list?.length||1)-1;markHunk(go)};
  setTimeout(look,go?30:260);
}
// The bar under the code belongs to the current block
function markHunk(go){
  const list=blocks2(),inner=editors?.getModifiedEditor();$('hunk').hidden=!view2?.models;$('hunk-drop').hidden=$('hunk-keep').hidden=true;
  hunk=Math.max(0,Math.min(hunk,list.length-1));
  $('change-at').textContent=view2?.models?(list.length?'Đoạn '+(hunk+1)+'/'+list.length:'Không còn khác biệt'):'';
  $('change-prev').disabled=$('change-next').disabled=!list.length&&changes?.files.length<2;
  const c=list[hunk];if(!c)return;
  const line=Math.max(1,c.modifiedStartLineNumber);
  if(go){inner.setPosition({lineNumber:line,column:1});inner.revealLineInCenter(line)}
  if(!view2.editable)return;
  $('hunk-drop').hidden=$('hunk-keep').hidden=false;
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
  if(files[at]){await openFile(files[at],by<0)}else $('changes-status').textContent=by>0?'Đã xem hết. Bấm Áp dụng khi bạn đồng ý.':'Đây là đoạn đầu tiên.';
}
function save(){
  clearTimeout(saveSoon);if(!view2?.dirty)return saving||Promise.resolve();
  const v=view2;
  return saving=(saving||Promise.resolve()).catch(()=>{}).then(async()=>{
    if(!v.dirty||v.models[1].isDisposed())return;v.dirty=false;
    try{v.hash=(await api('/sessions/'+v.session+'/draft/file','PUT',{path:v.path,text:v.models[1].getValue(),hash:v.hash})).hash}catch(e){v.dirty=true;throw e}
    const d=await api('/sessions/'+v.session+'/draft');if(changes&&d&&current===v.session){for(const f of changes.files)changes.counts[f]=d.counts[f]||[0,0];drawList()}
    $('changes-status').textContent='Đã lưu phần bạn sửa vào bản nháp.'});
}

/* ---------- One file ---------- */
const diffLines=text=>{const l=text.replace(/\n$/,'').split('\n'),at=l.findIndex(x=>x.startsWith('@@'));return at<0?l.filter(x=>/^(Binary |old mode|new mode)/.test(x)):l.slice(at)};
function showPlain(f,why){
  $('monaco').hidden=true;$('diff').hidden=false;const lines=diffLines(changes.diffs[f]||'').filter(l=>!l.startsWith('Binary '));
  $('diff').replaceChildren(...(why?[el('p',{textContent:why})]:[]),...lines.map(l=>el('span',{textContent:l||' ',className:l.startsWith('@@')?'head':l[0]==='+'?'add':l[0]==='-'?'cut':''})),...(lines.length||why?[]:[el('p',{textContent:'Tệp này không phải văn bản nên không so sánh được từng dòng.'})]));
  $('diff').scrollTop=0;$('change-at').textContent='';
}
async function openFile(f,last=false){
  const mine=++opening;await save();if(mine!==opening)return;
  $('hunk').hidden=true;
  shown=f;hunk=0;drawList();$('change-path').textContent=f;$('change-path').title=f;$('change-drop').textContent='Bỏ tệp này';
  const old=view2;view2=null;
  let file,why='';
  try{[file]=await Promise.all([api('/sessions/'+current+'/draft/file?path='+encodeURIComponent(f)),editor()])}catch(e){why=e.message||'Không tải được trình so sánh.'}
  if(mine!==opening)return;
  if(!file||why||!file.shown){editors?.setModel(null);old?.models?.forEach(m=>m.dispose());return showPlain(f,why)}
  $('diff').hidden=true;$('monaco').hidden=false;
  const m=window.monaco,make=(text,side)=>m.editor.createModel(text,undefined,m.Uri.from({scheme:'review',path:'/'+f,query:side+mine}));
  const models=[make(file.before,'a'),make(file.after,'b')];view2={path:f,session:current,hash:file.hash,editable:file.editable,models,dirty:false};
  m.editor.setTheme(darkNow()?'review-dark':'review');
    editors.updateOptions({readOnly:!file.editable,renderSideBySide:wide()&&kindOf(f)[0]==='M'});
  editors.setModel({original:models[0],modified:models[1]});old?.models?.forEach(x=>x.dispose());
  compared(true,last);
}

/* ---------- The list of files ---------- */
function countFiles(){
  const n=chosenFiles().length,all=changes?.files.length||0;
  $('apply').textContent=n===all?(all>1?'Áp dụng cả '+all+' tệp':'Áp dụng'):'Áp dụng '+n+'/'+all+' tệp';$('apply').disabled=!n;
  $('pick-every').checked=n===all;$('pick-every').indeterminate=n>0&&n<all;
}
function drawList(){
  $('changes-sum').replaceChildren(...tally(total(changes)));$('pick-files').hidden=changes.files.length<2;
  $('change-list').replaceChildren(...changes.files.map(f=>{const [k,say]=kindOf(f),dir=f.split('/').slice(0,-1).join('/');
    const box=el('input',{type:'checkbox',checked:!off.has(f),ariaLabel:'Áp dụng '+f,onchange:()=>{box.checked?off.delete(f):off.add(f);row.classList.toggle('off',!box.checked);countFiles()}});
    const row=el('div',{className:'cf'+(f===shown?' on':'')+(off.has(f)?' off':'')},box,el('button',{type:'button',title:f+' · '+say,onclick:()=>openFile(f).catch(tell)},el('span',{className:'kind '+k,textContent:k==='I'?'?':k}),el('span',{className:'name'},el('span',{textContent:base(f)}),...(dir?[el('small',{textContent:'\u200e'+dir})]:[])),el('span',{className:'tally'},...tally(changes.counts[f]||[0,0]))));
    return row}));
  countFiles();
}
async function drawChanges(want){
  const d=await api('/sessions/'+current+'/draft');summed='';
  if(!d){changes=null;$('changes').close();await refresh();return}
  changes=d;off=new Set([...off].filter(f=>d.files.includes(f)));sides={};$('sides').replaceChildren();$('changes-status').textContent='';$('discard').textContent='Bỏ hết';
  $('changes-note').textContent=(d.cut?'Phần xem trước đã cắt bớt. ':'')+(d.git?'Áp dụng sẽ tạo commit trên nhánh hiện tại, không push.':'Chưa đụng vào thư mục của bạn cho tới khi bấm Áp dụng.');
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
  $('hunk-keep').onclick=()=>step(1).catch(tell);$('hunk-drop').onclick=()=>{const c=blocks2()[hunk];if(c)undoHunk(c)};
  const side=()=>{$('change-side').textContent=wide()?'Hai cột':'Một cột';$('change-side').setAttribute('aria-pressed',wide())};side();addEventListener('resize',()=>{side();if(view2)editors.updateOptions({renderSideBySide:wide()&&kindOf(view2.path)[0]==='M'})});
  $('change-side').onclick=()=>{keep('review-wide',!wide());side();if(view2)editors.updateOptions({renderSideBySide:wide()&&kindOf(view2.path)[0]==='M'});setTimeout(()=>markHunk(true),200)};
  $('change-drop').onclick=()=>{const b=$('change-drop');if(b.textContent!=='Chắc chưa?'){b.textContent='Chắc chưa?';setTimeout(()=>{b.textContent='Bỏ tệp này'},3000);return}
    changeGuard(async()=>{const at=changes.files.indexOf(shown);await save();await api('/sessions/'+current+'/draft/drop','POST',{files:[shown]});await drawChanges(changes.files[at+1]||changes.files[at-1])})()};
  $('redo').onclick=changeGuard(async()=>{await save();const files=chosenFiles(),all=changes.files.length;$('changes').close();$('text').value=(files.length&&files.length<all?'Sửa tiếp trong bản nháp, ở '+files.join(', ')+': ':'Sửa tiếp trong bản nháp: ');setTimeout(()=>{$('text').focus();$('text').setSelectionRange(1e6,1e6)},50)});
  $('changes-close').onclick=()=>$('changes').close();
  $('changes').addEventListener('close',()=>{grow(false);save().then(()=>refresh()).catch(e=>{$('status').textContent=e.message})});
  $('changes').addEventListener('keydown',e=>{if(e.key==='F7'){e.preventDefault();step(e.shiftKey?-1:1).catch(tell)}else if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)){e.preventDefault();$('apply').click()}});
  $('apply').onclick=changeGuard(async()=>{await save();const some=chosenFiles().length<changes.files.length,r=await api('/sessions/'+current+'/draft/apply','POST',{choices:chosenSides(),...(some?{only:chosenFiles()}:{})});
    if(r.conflicts.length){$('sides').replaceChildren(el('p',{className:'hint',textContent:'Bạn và AI cùng sửa những tệp này. Chọn bản muốn giữ cho từng tệp rồi bấm Áp dụng lần nữa. Các tệp khác vẫn được gộp bình thường.'}),
        ...(r.conflicts.length>1?[el('div',{className:'row',style:'padding:0'},el('button',{type:'button',textContent:'Giữ hết bản của tôi',onclick:()=>pickAll('mine')}),el('button',{type:'button',textContent:'Lấy hết bản của AI',onclick:()=>pickAll('draft')}))]:[]),
        ...r.conflicts.map(f=>{const pick=el('select',{ariaLabel:'Bản muốn giữ cho '+f},el('option',{value:'mine',textContent:'Giữ bản của tôi'}),el('option',{value:'draft',textContent:'Lấy bản của AI'}));pick.dataset.file=f;return el('label',{style:'display:flex;gap:10px;align-items:center'},el('span',{className:'grow',textContent:f}),pick)}));
      $('changes-status').textContent='Chưa áp dụng gì. Hãy chọn ở trên.';return}
    if(view2)view2.dirty=false;await refresh();await drawChanges();$('status').textContent=$('changes-status').textContent='Đã áp dụng '+r.files.length+' tệp vào thư mục.'+(r.joined?.length?' '+r.joined.length+' tệp bạn đang sửa dở có cả phần của bạn lẫn của AI, và vẫn chưa commit.':'')});
  $('discard').onclick=async()=>{if($('discard').textContent!=='Bỏ hết thay đổi?'){$('discard').textContent='Bỏ hết thay đổi?';setTimeout(()=>{$('discard').textContent='Bỏ hết'},3000);return}
    await changeGuard(async()=>{clearTimeout(saveSoon);if(view2)view2.dirty=false;await api('/sessions/'+current+'/draft','DELETE');changes=null;$('changes').close();await refresh()})()};
});
return {sumUp,drawChanges};
})();
