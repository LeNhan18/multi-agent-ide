(() => {
'use strict';
// The editor page: files, tabs, search, Git, terminals and AI around Monaco Editor and xterm.js.
// The local server (ide.mjs) does the work on disk and only inside folders the user has granted.
const pane = document.getElementById('ide-editor');
const {svg} = window.officeIcons;
const VENDOR = new URL('./vendor/', document.baseURI).href;
const load = key => { try { return JSON.parse(localStorage.getItem('ai-office-wb-' + key)); } catch { return null; } };
const store = (key, value) => { try { localStorage.setItem('ai-office-wb-' + key, JSON.stringify(value)); } catch {} };
const prefs = {dark: false, wrap: false, minimap: true, size: 14, autosave: false, side: 260, ai: 400, panel: 240, view: 'files', aiOpen: false, ...load('prefs')};
const keep = () => store('prefs', prefs);
const el = (tag, props = {}, ...kids) => {
 const {data, aria, ...rest} = props, node = Object.assign(document.createElement(tag), rest);
 Object.assign(node.dataset, data); for (const k in aria) node.setAttribute('aria-' + k, aria[k]);
 node.append(...kids.filter(k => k !== null && k !== undefined && k !== false)); return node;
};
const icon = (name, title, onclick, extra = {}) => el('button', {type: 'button', className: 'wb-icon', title, onclick, innerHTML: svg(name), ...extra, aria: {label: title, ...extra.aria}});
const base = path => path.split('/').at(-1), dir = path => path.split('/').slice(0, -1).join('/');
const mac = /Mac/.test(navigator.platform), key = text => mac ? text.replace('Ctrl', '⌘').replace('Alt', '⌥') : text;

pane.innerHTML = `<div class="wb" id="wb">
<nav class="wb-acts" aria-label="Công cụ">
 <button type="button" data-view="files" title="Tệp (${key('Ctrl+Shift+E')})" aria-label="Tệp">${svg('files')}</button>
 <button type="button" data-view="search" title="Tìm trong dự án (${key('Ctrl+Shift+F')})" aria-label="Tìm trong dự án">${svg('search')}</button>
 <button type="button" data-view="git" title="Git (${key('Ctrl+Shift+G')})" aria-label="Git">${svg('branch')}<i id="wb-count" hidden></i></button>
 <span></span>
 <button type="button" id="wb-term" title="Terminal (${key('Ctrl+\`')})" aria-label="Terminal">${svg('terminal')}</button>
 <button type="button" id="wb-chat" title="Chat với AI (${key('Ctrl+L')})" aria-label="Chat với AI">${svg('chat')}</button>
 <button type="button" id="wb-theme" title="Nền sáng hoặc tối" aria-label="Nền sáng hoặc tối">${svg('palette')}</button>
</nav>
<aside class="wb-side" id="wb-side"><section id="wb-files"></section><section id="wb-search" hidden></section><section id="wb-git" hidden></section><div class="wb-grip x" style="right:0"></div></aside>
<div class="wb-center">
 <div class="wb-tabs"><div role="tablist" aria-label="Tệp đang mở" id="wb-tabs"></div><div class="wb-tools" id="wb-tools"></div></div>
 <div class="wb-crumb" id="wb-crumb" hidden></div><div class="wb-offer" id="wb-offer" hidden></div>
 <div class="wb-stage" id="wb-stage"><div id="wb-code" hidden></div><div id="wb-diff" hidden></div><div class="wb-pic" id="wb-pic" hidden></div><div class="wb-read" id="wb-read" tabindex="0" hidden></div><div class="wb-hello" id="wb-hello"></div></div>
 <div class="wb-panel" id="wb-panel" hidden><div class="wb-grip y"></div><header><div role="tablist" aria-label="Terminal và vấn đề" id="wb-ptabs"></div><div id="wb-ptools" style="display:flex"></div></header><div class="wb-terms" id="wb-terms"></div><div class="wb-scroll" id="wb-problems" hidden></div></div>
</div>
<aside class="wb-ai" id="wb-ai" aria-label="Chat với AI" hidden><div class="wb-grip x" style="left:0"></div><div class="wb-head"><h2>Chat với AI</h2></div><div class="wb-pad" id="wb-ai-off" hidden></div></aside>
<footer class="wb-status"><button type="button" id="st-branch" title="Đổi nhánh" hidden></button><button type="button" id="st-problems" title="Vấn đề trong tệp đang mở" hidden></button><output id="st-text" role="status"></output><button type="button" id="st-place" title="Đi tới dòng" hidden></button><button type="button" id="st-eol" class="wide" title="Kiểu xuống dòng" hidden></button><button type="button" id="st-lang" title="Ngôn ngữ" hidden></button></footer>
</div>`;
const by = id => document.getElementById(id), wb = by('wb'), stage = by('wb-stage');

/* ---------- Server ---------- */
class Failed extends Error { constructor(message, code, status) { super(message); this.code = code; this.status = status; } }
async function call(name, body, signal) {
 const query = body?.query, options = query ? {signal} : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({id: root?.id, ...body}), signal};
 let response, data;
 try { response = await fetch('/api/ide/' + name + (query ? '?' + new URLSearchParams({id: root?.id ?? '', ...query}) : ''), options); data = await response.json(); }
 catch (error) { if (error.name === 'AbortError') throw error; throw new Failed('Mất kết nối. Hãy mở lại AI Office.', 'offline'); }
 if (!response.ok) throw new Failed(data.error || 'Yêu cầu không thực hiện được.', data.code, response.status);
 return data;
}
const get = (name, query = {}, signal) => call(name, {query}, signal);
let sayTimer = 0;
function say(text, bad = false) {
 by('st-text').textContent = text; by('st-text').className = bad ? 'bad' : ''; clearTimeout(sayTimer);
 if (text) sayTimer = setTimeout(() => say(''), bad ? 15000 : 5000);
}
const guard = fn => async (...a) => { try { return await fn(...a); } catch (e) { if (e.name !== 'AbortError') say(e.message, true); if (!(e instanceof Failed) && e.name !== 'AbortError') console.error(e); } };

/* ---------- Small dialogs ---------- */
// Resolves to the chosen action, or null when closed. With `value` it resolves to the text typed.
function ask({title, text = '', value, actions = [['ok', 'Đồng ý']], select}) {
 return new Promise(done => {
  const input = value === undefined ? null : el('input', {type: 'text', value, maxLength: 1000, aria: {label: title}});
  const box = el('dialog', {className: 'wb-dlg'}), finish = v => { done(v); box.close(); box.remove(); };
  box.append(el('form', {onsubmit: e => { e.preventDefault(); finish(input ? input.value.trim() || null : actions[0][0]); }}, el('h2', {textContent: title}), text && el('p', {textContent: text}), input,
   el('div', {className: 'row'}, el('button', {type: 'button', textContent: 'Hủy', onclick: () => finish(null)}), ...actions.slice(1).map(([id, label]) => el('button', {type: 'button', textContent: label, onclick: () => finish(id)})), el('button', {className: 'primary', textContent: actions[0][1]}))));
  box.addEventListener('cancel', () => finish(null)); document.body.append(box); box.showModal();
  if (input) { input.focus(); input.setSelectionRange(...(select ?? [0, value.length])); } else box.querySelector('.primary').focus();
 });
}
let menuBox = null;
const closeMenu = () => { menuBox?.remove(); menuBox = null; };
function menu(event, items) {
 event.preventDefault(); closeMenu();
 menuBox = el('div', {className: 'wb-float wb-menu', role: 'menu'}, ...items.filter(Boolean).map(i => i === '-' ? el('hr') : el('button', {type: 'button', role: 'menuitem', onclick: () => { closeMenu(); i[1](); }}, i[0], i[2] && el('kbd', {textContent: key(i[2])}))));
 wb.append(menuBox); const at = event.currentTarget?.getBoundingClientRect?.(), x = event.clientX || at?.left || 0, y = event.clientY || at?.bottom || 0;
 menuBox.style.left = Math.max(4, Math.min(x, innerWidth - menuBox.offsetWidth - 6)) + 'px'; menuBox.style.top = Math.max(4, Math.min(y, innerHeight - menuBox.offsetHeight - 6)) + 'px';
 menuBox.querySelector('button')?.focus({preventScroll: true});
 menuBox.onkeydown = e => { const all = [...menuBox.querySelectorAll('button')], n = all.indexOf(document.activeElement); if (e.key === 'Escape') closeMenu(); else if (e.key === 'ArrowDown') all[(n + 1) % all.length].focus(); else if (e.key === 'ArrowUp') all.at(n - 1).focus(); else return; e.preventDefault(); e.stopPropagation(); };
}
addEventListener('pointerdown', e => { if (menuBox && !menuBox.contains(e.target)) closeMenu(); }, true);

/* ---------- Editor ---------- */
let monaco = null, code = null, differ = null, starting = null;
const script = src => new Promise((ok, no) => document.head.append(el('script', {src, onload: ok, onerror: () => no(Error('Không tải được trình soạn thảo.'))})));
function start() {
 return starting ??= (async () => {
  document.head.append(el('link', {rel: 'stylesheet', href: VENDOR + 'xterm/xterm.css'}));
  await script(VENDOR + 'xterm/xterm.js'); await script(VENDOR + 'monaco/vs/loader.js');
  window.require.config({paths: {vs: VENDOR + 'monaco/vs'}});
  await new Promise((ok, no) => window.require(['vs/editor/editor.main'], ok, no));
  monaco = window.monaco;
  // One file is known at a time, so imports cannot be resolved: check syntax, not types.
  for (const lang of [monaco.languages.typescript.typescriptDefaults, monaco.languages.typescript.javascriptDefaults]) {
   lang.setDiagnosticsOptions({noSemanticValidation: true, noSuggestionDiagnostics: true});
   lang.setCompilerOptions({allowNonTsExtensions: true, allowJs: true, target: 99, module: 99, moduleResolution: 2, jsx: 1});
  }
  monaco.editor.defineTheme('office', {base: 'vs', inherit: true, rules: [], colors: {'editor.background': '#ffffff', 'editorLineNumber.foreground': '#9aa7a0', 'editorLineNumber.activeForeground': '#1b63e0', 'editor.selectionBackground': '#cfe5da', 'editorCursor.foreground': '#1b63e0', 'focusBorder': '#1b63e0', 'editor.lineHighlightBackground': '#f4f7f5', 'editor.lineHighlightBorder': '#00000000'}});
  monaco.editor.defineTheme('office-dark', {base: 'vs-dark', inherit: true, rules: [], colors: {'editor.background': '#1e2227', 'editor.lineHighlightBackground': '#262b32', 'editor.lineHighlightBorder': '#00000000', 'editorCursor.foreground': '#7cb1ff'}});
  const options = {automaticLayout: true, fontFamily: 'Consolas, "Cascadia Code", ui-monospace, Menlo, monospace', scrollBeyondLastLine: false, smoothScrolling: true, padding: {top: 8}, fixedOverflowWidgets: true, bracketPairColorization: {enabled: true}, inlineSuggest: {enabled: true}, stickyScroll: {enabled: true}};
  code = monaco.editor.create(by('wb-code'), {...options, model: null});
  differ = monaco.editor.createDiffEditor(by('wb-diff'), {...options, originalEditable: false, renderSideBySide: innerWidth > 900});
  applyPrefs();
  const {KeyMod: M, KeyCode: K} = monaco;
  // Monaco handles these itself while it has focus, so they are sent on to the page's own commands.
  for (const [keys, id] of [[K.F1, 'commands'], [M.CtrlCmd | K.KeyK, 'ai-edit'], [M.CtrlCmd | K.KeyL, 'ai-chat'], [M.CtrlCmd | K.KeyG, 'line']])
   monaco.editor.addEditorAction({id: 'office.' + id, label: COMMANDS[id][0], keybindings: [keys], run: () => run(id)});
  for (const [id, label, order] of [['ai-edit', 'AI: Sửa đoạn này…', 1], ['ai-explain', 'AI: Giải thích', 2], ['ai-review', 'AI: Tìm lỗi', 3], ['ai-chat', 'AI: Gửi đoạn này vào chat', 4]])
   monaco.editor.addEditorAction({id: 'office.menu.' + id, label, contextMenuGroupId: '0_ai', contextMenuOrder: order, run: () => run(id)});
  monaco.editor.registerEditorOpener({openCodeEditor: (_, resource, at) => {
  if (resource.scheme !== 'file') return false; const r = at && ('startLineNumber' in at ? {line: at.startLineNumber, column: at.startColumn} : {line: at.lineNumber, column: at.column});
  openFile(decodeURIComponent(resource.path.slice(1)), r); return true;
 }});
 code.onMouseDown(e => { if (e.target.type === 4 && e.target.element?.classList.contains('wb-mark')) { const f = gitState?.changed?.find(c => c.path === active?.path); if (f) openDiff(f, 'work'); } });
 code.onDidChangeCursorPosition(place); code.onDidChangeModel(place); code.onDidChangeModelLanguage(place);
  monaco.editor.onDidChangeMarkers(problems); watchConflicts(); suggestCode(); helpPython();
 })().catch(error => { starting = null; throw error; });
}
/* ---------- Python: Jedi and Ruff in the server do what Monaco does by itself for JavaScript ---------- */
let pythonOff = false;
function helpPython() {
 const K = monaco.languages.CompletionItemKind, S = monaco.languages.SymbolKind, kinds = {function: K.Function, class: K.Class, module: K.Module, keyword: K.Keyword, param: K.Variable, property: K.Property, statement: K.Variable, instance: K.Variable, path: K.File};
 const at = p => ({line: p.lineNumber, column: p.column - 1}), docOf = model => [...docs.values()].find(d => d.model === model && !d.untitled), one = (line, column, name = '') => new monaco.Range(line, column + 1, line, column + 1 + name.length);
 const ask = async (what, model, position, token, more) => {
  const doc = docOf(model); if (pythonOff || !root || !doc) return null; const version = model.getVersionId();
  const answer = await call('python', {do: what, path: doc.path, text: model.getValue(), ...(position && at(position)), ...more});
  if (answer.off) pythonOff = true; return token?.isCancellationRequested || model.isDisposed() || (what !== 'complete' && model.getVersionId() !== version) ? null : answer.result;
 };
 const quiet = work => async (...a) => { try { return await work(...a); } catch { return null; } };
 const places = async found => { const out = []; for (const p of found ?? []) { const doc = await docFor(p.path).catch(() => null); if (doc?.model) out.push({uri: doc.model.uri, range: one(p.line, p.column, p.name)}); } return out; };
 monaco.languages.registerCompletionItemProvider('python', {triggerCharacters: ['.'], provideCompletionItems: quiet(async (model, position, _, token) => {
  const word = model.getWordUntilPosition(position), range = new monaco.Range(position.lineNumber, word.startColumn, position.lineNumber, position.column), found = await ask('complete', model, position, token);
  return found && {suggestions: found.map((c, i) => ({label: c.name, insertText: c.name, kind: kinds[c.kind] ?? K.Text, range, sortText: String(i).padStart(4, '0')}))}; })});
 monaco.languages.registerHoverProvider('python', {provideHover: quiet(async (model, position, token) => { const text = await ask('hover', model, position, token); return text ? {contents: [{value: text}]} : null; })});
 monaco.languages.registerSignatureHelpProvider('python', {signatureHelpTriggerCharacters: ['(', ','], provideSignatureHelp: quiet(async (model, position, token) => { const s = await ask('signature', model, position, token); return s && {dispose() {}, value: {activeSignature: 0, activeParameter: s.at, signatures: [{label: s.name + '(' + s.params.join(', ') + ')', documentation: s.about, parameters: s.params.map(label => ({label}))}]}}; })});
 monaco.languages.registerDefinitionProvider('python', {provideDefinition: quiet(async (model, position, token) => { const found = await ask('definition', model, position, token); if (found?.outside) say('Phần này nằm trong thư viện, ngoài thư mục đang mở.'); return places(found?.places); })});
 monaco.languages.registerReferenceProvider('python', {provideReferences: quiet(async (model, position, _, token) => places(await ask('references', model, position, token)))});
 monaco.languages.registerRenameProvider('python', {provideRenameEdits: async (model, position, name, token) => {
  try { const files = await ask('rename', model, position, token, {name}), edits = []; if (!files) return {edits, rejectReason: 'Không đổi được tên này.'};
   for (const [path, text] of Object.entries(files)) { const doc = await docFor(path); if (!doc.model) continue; if (isDirty(doc) && doc.model !== model) return {edits: [], rejectReason: 'Hãy lưu ' + path + ' trước khi đổi tên.'}; edits.push(...changed(doc.model, text).map(textEdit => ({resource: doc.model.uri, versionId: undefined, textEdit}))); }
   return {edits}; } catch (e) { return {edits: [], rejectReason: e.message}; } }});
 monaco.languages.registerDocumentSymbolProvider('python', {provideDocumentSymbols: quiet(async (model, token) => (await ask('symbols', model, null, token) ?? []).map(s => ({name: s.name, detail: '', containerName: s.in, tags: [], kind: {class: S.Class, method: S.Method, function: S.Function}[s.kind] ?? S.Variable, range: new monaco.Range(s.start[0], s.start[1] + 1, s.end[0], s.end[1] + 1), selectionRange: one(s.line, s.column, s.name)})))});
 monaco.languages.registerDocumentFormattingEditProvider('python', {provideDocumentFormattingEdits: async (model, _, token) => { try { const text = await ask('format', model, null, token); return text == null ? [] : changed(model, text); } catch (e) { say(e.message, true); return []; } }});
 // Only the lines between the common start and end change, so the cursor and the marks elsewhere stay
 function changed(model, text) {
  const a = model.getLinesContent(), b = text.replace(/\r\n?/g, '\n').split('\n'); let from = 0, end = 0;
  while (from < a.length && from < b.length && a[from] === b[from]) from++;
  while (end < a.length - from && end < b.length - from && a[a.length - 1 - end] === b[b.length - 1 - end]) end++;
  if (from === a.length && a.length === b.length) return [];
  // Taking in one unchanged line on either side keeps the line breaks simple
  if (from) from--; else if (end) end--;
  const last = a.length - end;
  return [{range: new monaco.Range(from + 1, 1, last, model.getLineMaxColumn(last)), text: b.slice(from, b.length - end).join(model.getEOL())}];
 }
 const check = quiet(async model => { const found = await ask('problems', model); if (found && !model.isDisposed()) monaco.editor.setModelMarkers(model, 'ruff', found.map(p => ({severity: p.bad ? 8 : 4, message: p.text, code: p.code, source: 'ruff', startLineNumber: p.from.row, startColumn: p.from.column, endLineNumber: p.to.row, endColumn: p.to.column}))); });
 const watch = model => { if (model.uri.scheme !== 'file' || model.getLanguageId() !== 'python') return; let timer = setTimeout(() => check(model), 300); model.onDidChangeContent(() => { clearTimeout(timer); timer = setTimeout(() => check(model), 700); }); model.onWillDispose(() => clearTimeout(timer)); };
 monaco.editor.onDidCreateModel(m => setTimeout(() => { if (!m.isDisposed()) watch(m); })); monaco.editor.getModels().forEach(watch);
}
function applyPrefs() {
 wb.classList.toggle('dark', prefs.dark); document.body.classList.toggle('wb-dark', prefs.dark); if (chatReady) post({type: 'ai-office:theme', dark: prefs.dark, keys: SHORT, inset: window.windowInset?.() || 0});
 for (const k of ['side', 'ai', 'panel']) wb.style.setProperty('--' + k, prefs[k] + 'px');
 if (!monaco) return;
 monaco.editor.setTheme(prefs.dark ? 'office-dark' : 'office');
 const options = {wordWrap: prefs.wrap ? 'on' : 'off', minimap: {enabled: prefs.minimap && innerWidth > 1000}, fontSize: prefs.size};
 code.updateOptions(options); differ.updateOptions({...options, minimap: {enabled: false}});
 for (const t of terms.values()) { t.view.options.theme = termTheme(); t.view.options.fontSize = prefs.size - 1; fitSoon(); }
}
const change = (name, value) => { prefs[name] = value; keep(); applyPrefs(); };

/* ---------- Documents and tabs ---------- */
// docs: an open text file, shared by its editor tab and its diff tab. tabs: what the strip shows.
let root = null, tabs = [], active = null, untitled = 0;
const docs = new Map();
// Deleted on disk and not edited: nothing of the user's to save.
const onlyGone = doc => doc.gone && doc.wasClean && doc.goneAt === doc.model.getAlternativeVersionId();
const isDirty = doc => doc && doc.model.getAlternativeVersionId() !== doc.savedAt;
const uri = path => monaco.Uri.from({scheme: 'file', path: '/' + path});
// Unsaved text is also kept in the browser, so a crash or a closed window does not lose it.
// Each browser tab keeps its own copy; a tab holds a lock while it is open, so only those of closed tabs are restored.
const tabName = Math.random().toString(36).slice(2, 10), alive = navigator.locks ? new Promise(ok => navigator.locks.request('ai-office-tab-' + tabName, () => { ok(); return new Promise(() => {}); })) : null;
const backupKey = () => 'unsaved:' + (root?.path ?? '') + '|' + tabName; let backupTimer = 0;
function backupNow() {
  clearTimeout(backupTimer);
  const kept = [...docs.values()].filter(isDirty).map(d => ({path: d.path, text: d.model.getValue(), hash: d.hash, bom: d.bom, untitled: d.untitled})).filter(d => d.text.length < 1e6);
  if (kept.length) store(backupKey(), kept); else try { localStorage.removeItem('ai-office-wb-' + backupKey()); } catch {}
}
function backup() { clearTimeout(backupTimer); backupTimer = setTimeout(backupNow, 400); }
addEventListener('pagehide', () => { if (docs.size) backupNow(); });
async function restoreUnsaved() {
 const prefix = 'ai-office-wb-unsaved:' + root.path, from = root, open = new Set(((await navigator.locks?.query())?.held ?? []).map(l => l.name)); let count = 0, names = [];
 try { names = Object.keys(localStorage).filter(n => (n === prefix || n.startsWith(prefix + '|')) && !open.has('ai-office-tab-' + n.slice(prefix.length + 1))); } catch {}
 for (const kept of names.flatMap(n => load(n.slice('ai-office-wb-'.length)) ?? [])) {
  const file = kept.untitled ? {kind: 'text', text: ''} : await get('file', {path: kept.path}).catch(() => ({kind: 'text', text: '', bom: kept.bom}));
  if (from !== root) return;
  if (file.kind === 'text' && file.text === kept.text) continue;
  // A second version of the same file, or one that is no longer text on disk, opens as a copy of its own.
  let path = kept.path, untitled = kept.untitled;
  if (docs.get(path)?.model.getValue() === kept.text) continue;
  if (docs.has(path) || file.kind !== 'text') { untitled = true; for (let n = 1; docs.has(path = base(kept.path).replace(/(\.[^.]*)?$/, ` - bản chưa lưu${n > 1 ? ' ' + n : ''}$1`)); n++); }
  // The version it was based on is kept, so saving still notices a change made on disk since.
  const doc = makeDoc(path, {text: untitled ? '' : file.text, bom: file.bom, hash: untitled ? undefined : kept.hash, untitled}); doc.model.setValue(kept.text); doc.savedAt = -1; addTab({kind: 'file', path}); count++;
 }
 backupNow(); // this tab holds the text now, so only then do the old copies go
 try { for (const n of names) localStorage.removeItem(n); } catch {}
 if (count) say(`Đã khôi phục ${count} tệp chưa lưu từ lần trước.`);
}
function makeDoc(path, file) {
 monaco.editor.getModel(uri(path))?.dispose();
 const doc = {path, model: monaco.editor.createModel(file.text, undefined, uri(path)), hash: file.hash, bom: file.bom, view: null, untitled: file.untitled};
 doc.savedAt = file.untitled && file.text ? -1 : doc.model.getAlternativeVersionId();
 let timer = 0;
 doc.model.onDidChangeContent(() => { if (!doc.loading && isDirty(doc) && !doc.untitled && !tabs.some(t => t.path === path)) tabs.push({kind: 'file', path}); drawTabs(); backup(); markSoon(); if (active?.kind === 'preview' && active.path === path) drawPreview(path); clearTimeout(timer); if (prefs.autosave && !doc.untitled) timer = setTimeout(() => { if (isDirty(doc)) save(doc); }, 1200); });
 docs.set(path, doc); return doc;
}
// Rename, references and Go to Definition need the other JavaScript and TypeScript files too.
const CODE = /\.[cm]?[jt]sx?$/i; let learned = null;
const learnProject = guard(async () => {
 if (!root || learned === root) return; const from = learned = root, {files} = await get('files'), queue = files.filter(f => CODE.test(f) && !/\.min\.js$/.test(f)).slice(0, 400); let size = 0;
 await Promise.all(Array.from({length: 6}, async () => { for (let f; (f = queue.shift()) && from === root && size < 8e6;) { if (docs.has(f)) continue; const file = await get('file', {path: f}).catch(() => null); if (file?.kind !== 'text' || from !== root || docs.has(f)) continue; size += file.size; if (file.size < 3e5) makeDoc(f, file); } }));
});
async function docFor(path) {
 if (docs.has(path)) return docs.get(path);
 const file = await get('file', {path});
 if (file.kind !== 'text') return file;
 return docs.get(path) ?? makeDoc(path, file);
}
const tabId = tab => tab.kind + ':' + (tab.side ?? '') + (tab.commit ?? '') + ':' + tab.path;
function addTab(tab) {
 const found = tabs.find(t => tabId(t) === tabId(tab));
 if (!found) tabs.splice(active ? tabs.indexOf(active) + 1 : tabs.length, 0, tab);
 return found ?? tab;
}
const openFile = guard(async (path, at) => {
 await start(); const from = root, doc = await docFor(path);
 if (from !== root) return;
 await show(addTab(doc.model ? {kind: 'file', path} : {kind: doc.kind, path, size: doc.size}));
 if (at && doc.model) { const end = at.column + (at.length ?? 0); code.setSelection({startLineNumber: at.line, startColumn: at.column, endLineNumber: at.line, endColumn: end}); code.revealLineInCenter(at.line); }
 if (innerWidth <= 860) side(false);
 if (doc.model) code.focus(); if (CODE.test(path)) learnProject();
});
// side: 'work' compares the file with the index, 'staged' the index with the last commit.
const openDiff = guard(async (item, kind) => { await start(); await show(addTab({kind: 'diff', path: item.path, from: item.from, side: kind, state: item.state})); if (innerWidth <= 860) side(false); });
let diffModels = [], showing = 0; const shut = [], trail = []; let step = -1;
const lang = path => monaco.editor.createModel('', undefined, monaco.Uri.from({scheme: 'peek', path: '/' + path, query: String(++showing)}));
async function show(tab) {
 const turn = ++showing;
 if (active?.kind === 'file' && docs.get(active.path)) docs.get(active.path).view = code.saveViewState();
 active = tab; drawTabs(); if (tab?.kind === 'file' && trail[step]?.path !== tab.path) { trail.splice(step + 1, 99, {path: tab.path}); step = trail.length - 1; }
 let before, after, doc = tab && docs.get(tab.path);
 if (tab?.kind === 'diff') {
  const text = ref => get('show', {path: tab.path, ref}).then(r => r.text), was = tab.commit ? text(tab.commit + '^') : tab.side === 'clash' ? get('file', {path: tab.path}).then(f => f.text ?? '', () => '') : tab.side === 'staged' && tab.from ? get('show', {path: tab.from, ref: 'HEAD'}).then(r => r.text) : text(tab.side === 'staged' ? 'HEAD' : 'index');
  const [a, b] = await Promise.all([was, tab.commit ? text(tab.commit) : tab.side === 'staged' ? text('index') : tab.state === 'D' ? '' : docFor(tab.path)]);
  if (active !== tab) return;
  if (a === null || b === null || b.kind) { place(); return stageFor('pic', el('p', {textContent: 'Tệp này không phải văn bản nên không so sánh được.'})); }
  before = lang(tab.path); before.setValue(a); after = b.model ?? lang(tab.path); if (!b.model) after.setValue(b);
 } else if (tab?.kind === 'offer') { doc = docs.get(tab.path); before = doc.model; after = lang(tab.path); after.setValue(tab.text); }
 if (turn !== showing && active !== tab) return;
 const old = diffModels; diffModels = [];
 if (before) {
  if (before !== doc?.model) diffModels.push(before); if (after !== docs.get(tab.path)?.model) diffModels.push(after);
  differ.setModel({original: before, modified: after}); differ.updateOptions({readOnly: after !== docs.get(tab.path)?.model});
  stageFor('diff');
 } else if (tab?.kind === 'file') { differ.setModel(null); code.setModel(doc.model); if (doc.view) code.restoreViewState(doc.view); stageFor('code'); }
 else if (tab?.kind === 'preview') { stageFor('read'); drawPreview(tab.path); }
 else if (tab) stageFor('pic', tab.kind === 'image' ? el('img', {alt: base(tab.path), src: '/api/ide/raw?' + new URLSearchParams({id: root.id, path: tab.path, t: Date.now()})}) : el('p', {textContent: tab.kind === 'large' ? 'Tệp lớn hơn 5 MB nên không mở ở đây.' : 'Tệp nhị phân, không xem được dạng chữ.'}));
 else { code?.setModel(null); hello(); stageFor('hello'); }
 for (const m of old) m.dispose();
 place(); problems(); markSoon(); reveal(tab?.path); remember(); offer();
}
function stageFor(id, content) {
 for (const node of stage.children) node.hidden = node.id !== 'wb-' + id;
 if (content) by('wb-pic').replaceChildren(content);
}
function drawTabs() {
 by('wb-tabs').replaceChildren(...tabs.map(tab => {
  const doc = docs.get(tab.path), dirty = tab.kind !== 'offer' && !(tab.kind === 'diff' && (tab.side === 'staged' || tab.commit)) && isDirty(doc);
  const name = {diff: base(tab.path) + (tab.commit ? ` (${tab.short})` : {staged: ' (đã chọn)', clash: ' (trên máy ↔ của tôi)'}[tab.side] ?? ' (thay đổi)'), preview: 'Xem ' + base(tab.path), offer: base(tab.path) + ' (AI đề xuất)'}[tab.kind] ?? base(tab.path);
  const node = el('div', {className: 'wb-tab' + (dirty ? ' dirty' : '') + (doc?.gone ? ' gone' : ''), role: 'tab', tabIndex: tab === active ? 0 : -1, title: tab.path + (doc?.gone ? ' · đã bị xóa trên máy' : dirty ? ' · chưa lưu' : ''), aria: {selected: tab === active},
   onclick: () => guard(show)(tab), onauxclick: e => { if (e.button === 1) { e.preventDefault(); close(tab); } }, oncontextmenu: e => menu(e, [['Đóng', () => close(tab), 'Alt+W'], ['Đóng các tab khác', () => closeAll(tabs.filter(t => t !== tab))], ['Đóng tất cả', () => closeAll([...tabs])], '-', ['Chép đường dẫn', () => copy(tab.path)], tab.kind !== 'file' && docs.has(tab.path) && ['Mở tệp', () => openFile(tab.path)]]),
   onkeydown: e => { const n = tabs.indexOf(tab) + ({ArrowRight: 1, ArrowLeft: -1}[e.key] ?? 0); if (e.key.startsWith('Arrow') && tabs[n]) guard(show)(tabs[n]).then(() => by('wb-tabs').children[n]?.focus()); if (e.key === 'Delete') close(tab); }},
   kind(tab.path), el('span', {className: 'name', textContent: name}), tabs.some(t => t !== tab && t.path !== tab.path && base(t.path) === base(tab.path)) && dir(tab.path) ? el('small', {textContent: dir(tab.path).split('/').at(-1)}) : '', icon('close', 'Đóng ' + base(tab.path), e => { e.stopPropagation(); close(tab); }, {className: 'wb-icon x', tabIndex: -1}));
  return node;
 }));
 by('wb-tabs').querySelector('[aria-selected=true]')?.scrollIntoView({block: 'nearest', inline: 'nearest'});
 const crumb = by('wb-crumb'), file = active?.kind === 'file', doc = docs.get(active?.path); crumb.hidden = !active;
 if (active) crumb.replaceChildren(el('span', {textContent: (doc?.untitled ? 'Chưa lưu vào thư mục' : active.path.replaceAll('/', ' › '))}));
 by('wb-tools').replaceChildren(...(file ? [icon('spark', 'Sửa bằng AI (' + key('Ctrl+K') + ')', () => run('ai-edit')), /\.(md|markdown|svg)$/i.test(active.path) && icon('search', 'Xem trước', () => run('preview')), icon('check', 'Lưu (' + key('Ctrl+S') + ')', () => run('save'), {disabled: !isDirty(doc)})].filter(Boolean) : []));
}
async function close(tab, quiet = false) {
 const doc = docs.get(tab.path), last = !tabs.some(t => t !== tab && t.path === tab.path);
 if (last && isDirty(doc) && !quiet) {
  const choice = await ask({title: 'Lưu thay đổi trong ' + base(tab.path) + '?', text: 'Nếu không lưu, phần vừa sửa sẽ mất.', actions: [['save', 'Lưu'], ['drop', 'Không lưu']]});
  if (!choice || (choice === 'save' && !await save(doc))) return false;
 }
 const n = tabs.findIndex(t => tabId(t) === tabId(tab)); if (n < 0) return true;
 const closed = tabs.splice(n, 1)[0]; if (closed.kind === 'file' && !doc?.untitled) shut.push(closed.path);
 if (closed === active) { active = null; await guard(show)(tabs[Math.min(n, tabs.length - 1)] ?? null); } else drawTabs();
 if (doc && !tabs.some(t => t.path === tab.path) && docs.get(tab.path) === doc && !(CODE.test(doc.path) && !isDirty(doc) && !quiet)) { docs.delete(tab.path); doc.model.dispose(); backup(); }
 remember(); return true;
}
async function closeAll(list) { for (const tab of list) if (!await close(tab)) return false; return true; }
function remember() { if (root) store('open:' + root.path, {tabs: tabs.filter(t => t.kind === 'file' && !docs.get(t.path)?.untitled).map(t => t.path), active: active?.kind === 'file' ? active.path : null}); }

async function save(doc) {
 if (!doc) return false;
 if (doc.untitled) return saveAs(doc);
 if (doc.saving) return doc.saving;
 return doc.saving = (async () => {
  const version = doc.model.getAlternativeVersionId(), body = {path: doc.path, text: doc.model.getValue(), bom: doc.bom};
  try { Object.assign(doc, await call('save', {...body, hash: doc.hash}), {gone: false}); }
  catch (error) {
   if (error.code !== 'changed') { say(error.message, true); return false; }
   const choice = await ask({title: base(doc.path) + ' đã thay đổi trên máy', text: 'Một chương trình khác đã sửa hoặc xóa tệp này sau khi bạn mở. Hãy so sánh trước nếu chưa chắc.', actions: [['compare', 'So sánh hai bản'], ['mine', 'Ghi bản của tôi'], ['theirs', 'Lấy bản trên máy']]});
   if (choice === 'compare') { show(addTab({kind: 'diff', path: doc.path, side: 'clash'})); return false; }
   if (choice === 'theirs') return reload(doc, true);
   if (choice !== 'mine') return false;
   try { Object.assign(doc, await call('save', body)); } catch (e) { say(e.message, true); return false; }
  }
  doc.savedAt = version; drawTabs(); backup(); say('Đã lưu ' + doc.path); return true;
 })().finally(() => { doc.saving = null; });
}
async function saveAs(doc) {
 if (!root) { const link = el('a', {href: URL.createObjectURL(new Blob([doc.model.getValue()])), download: doc.path}); link.click(); setTimeout(() => URL.revokeObjectURL(link.href), 1000); doc.savedAt = doc.model.getAlternativeVersionId(); drawTabs(); return true; }
 const path = await ask({title: 'Lưu vào ' + root.name, text: 'Nhập tên tệp, có thể kèm thư mục con.', value: doc.path, actions: [['ok', 'Lưu']]});
 if (!path) return false;
 try { await call('save', {path, text: doc.model.getValue(), hash: null}); }
 catch (error) { say(error.code === 'changed' ? 'Đã có tệp trùng tên.' : error.message, true); return false; }
 const tab = tabs.find(t => t.path === doc.path); doc.savedAt = doc.model.getAlternativeVersionId(); await close(tab, true); await openFile(path); refreshTree(); return true;
}
// Files read only for their symbols have no tab. When one goes away on disk, so does its copy here.
function forget(doc) { if (docs.get(doc.path) === doc) docs.delete(doc.path); doc.model.dispose(); }
const forgetUnder = path => { for (const d of [...docs.values()]) if ((d.path === path || d.path.startsWith(path + '/')) && !tabs.some(t => t.path === d.path)) forget(d); };
async function reload(doc, force = false) {
 if (doc.untitled || (isDirty(doc) && !force && !doc.gone)) return false;
 let file; try { file = await get('file', {path: doc.path}); } catch (error) { if (error.code === 'missing' && !tabs.some(t => t.path === doc.path)) forget(doc); else if (error.code === 'missing') { if (!doc.gone) { doc.gone = true; doc.wasClean = !isDirty(doc); doc.goneAt = doc.model.getAlternativeVersionId(); doc.was = doc.hash; doc.hash = null; doc.savedAt = -1; drawTabs(); } } return false; }
 if (doc.gone) { doc.gone = false; doc.hash = doc.was; if (onlyGone({...doc, gone: true})) force = true; drawTabs(); }
 if (file.kind !== 'text' || (file.hash === doc.hash && !force) || (isDirty(doc) && !force) || doc.model.isDisposed()) return false;
 const at = active?.path === doc.path ? code.saveViewState() : null;
 doc.hash = file.hash; doc.bom = file.bom;
 // An edit instead of a new value, so the change can be undone
 doc.loading = true; if (doc.model.getValue() !== file.text) { doc.model.pushStackElement(); doc.model.pushEditOperations([], [{range: doc.model.getFullModelRange(), text: file.text}], () => null); doc.model.pushStackElement(); }
 doc.loading = false; doc.savedAt = doc.model.getAlternativeVersionId(); if (at) code.restoreViewState(at); drawTabs(); return true;
}
async function newFile(text = '', name) {
 await start(); let path = name; while (!path || docs.has(path)) path = 'Chưa đặt tên ' + ++untitled + (name ? ' ' + name : '.txt');
 makeDoc(path, {text, untitled: true}); await show(addTab({kind: 'file', path})); code.focus();
}
/* Changed lines, marked in the margin against the version Git would compare with */
let markTimer = 0, action0 = ''; const markSoon = () => { clearTimeout(markTimer); markTimer = setTimeout(markLines, 250); };
const gitSign = () => JSON.stringify([gitState?.branch, gitState?.ahead, gitState?.staged, gitState?.changed]);
// Myers' shortest edit, over the lines left after the common start and end
function lineChanges(a, b) {
 let s = 0, ea = a.length, eb = b.length; while (s < ea && s < eb && a[s] === b[s]) s++; while (ea > s && eb > s && a[ea - 1] === b[eb - 1]) { ea--; eb--; }
 const n = ea - s, m = eb - s; if (!n && !m) return []; if (!n || !m || n + m > 6000) return [[s, ea, s, eb]];
 const v = new Map([[1, 0]]), saved = []; let d = 0, x, y;
 outer: for (;; d++) { if (d > 700) return [[s, ea, s, eb]]; saved.push(new Map(v)); for (let k = -d; k <= d; k += 2) { x = k === -d || (k !== d && v.get(k - 1) < v.get(k + 1)) ? v.get(k + 1) : v.get(k - 1) + 1; y = x - k; while (x < n && y < m && a[s + x] === b[s + y]) { x++; y++; } v.set(k, x); if (x >= n && y >= m) break outer; } }
 const out = []; x = n; y = m;
 for (; d > 0; d--) { const w = saved[d], k = x - y, down = k === -d || (k !== d && w.get(k - 1) < w.get(k + 1)), pk = down ? k + 1 : k - 1, px = w.get(pk), py = px - pk, cx = down ? px : px + 1, cy = down ? py + 1 : py, last = out[0];
  if (last && last[0] === s + cx && last[2] === s + cy) { last[0] = s + px; last[2] = s + py; } else out.unshift([s + px, s + cx, s + py, s + cy]); x = px; y = py; }
 return out;
}
const markLines = guard(async () => {
 const doc = active?.kind === 'file' && docs.get(active.path); if (!doc || !gitState?.repo || doc.untitled) return;
 if (doc.base === undefined) { const known = marks.get(doc.path); doc.base = known === 'U' || known === '!' ? null : (await get('show', {path: doc.path, ref: 'index'})).text; }
 if (doc.model.isDisposed() || active?.path !== doc.path) return;
 const spots = doc.base === null || (doc.base === '' && marks.get(doc.path) !== 'M') ? [] : lineChanges(doc.base.split(/\r?\n/), doc.model.getLinesContent()).map(([a, b, c, d]) => ({range: new monaco.Range(Math.max(1, c === d ? c : c + 1), 1, Math.max(1, d), 1), options: {isWholeLine: true, linesDecorationsClassName: 'wb-mark ' + (c === d ? 'cut' : a === b ? 'add' : 'mod'), overviewRuler: {position: 1, color: c === d ? '#c0332b' : a === b ? '#1f9d62' : '#2f74d0'}}}));
 doc.spots = doc.model.deltaDecorations(doc.spots ?? [], spots);
});
function place() {
 const file = active?.kind === 'file' && code?.getModel(), at = file && code.getPosition();
 for (const id of ['st-place', 'st-eol', 'st-lang']) by(id).hidden = !file;
 if (!file) return;
 by('st-place').textContent = `Dòng ${at.lineNumber}, cột ${at.column}`; by('st-eol').textContent = file.getEOL() === '\n' ? 'LF' : 'CRLF';
 by('st-lang').textContent = monaco.languages.getLanguages().find(l => l.id === file.getLanguageId())?.aliases?.[0] ?? file.getLanguageId();
}
async function copy(text) { try { await navigator.clipboard.writeText(text); say('Đã chép.'); } catch { say('Trình duyệt không cho chép.', true); } }

/* ---------- Preview ---------- */
// Markdown becomes DOM nodes and text, never HTML, so a file cannot run anything here.
const decoded = text => { try { return decodeURIComponent(text); } catch { return text; } };
function inline(text, from) {
 const out = [], pattern = /`([^`\n]+)`|!\[([^\]\n]*)\]\(([^)\s]+)[^)]*\)|\[([^\]\n]+)\]\(([^)\s]+)[^)]*\)|\*\*(.+?)\*\*|~~(.+?)~~|(?<![\w*])[*_]([^*_\n]+)[*_](?![\w*])|(https?:\/\/[^\s<>()]+)/g; let at = 0, m;
 const local = link => { const parts = (link[0] === '/' ? '' : dir(from)).split('/'); for (const p of link.split('#')[0].split('/')) if (p === '..') parts.pop(); else if (p && p !== '.') parts.push(p); return parts.filter(Boolean).join('/'); };
 const link = (label, href) => /^https?:/i.test(href) ? el('a', {href, target: '_blank', rel: 'noopener noreferrer'}, ...label) : href[0] === '#' || /^[a-z][a-z0-9+.-]*:/i.test(href) ? el('span', {}, ...label) : el('a', {href: '#', onclick: e => { e.preventDefault(); openFile(decoded(local(href))); }}, ...label);
 while ((m = pattern.exec(text))) {
  out.push(text.slice(at, m.index)); at = pattern.lastIndex;
  out.push(m[1] !== undefined ? el('code', {textContent: m[1]}) : m[3] !== undefined ? /^https?:/i.test(m[3]) ? link([m[2] || m[3]], m[3]) : el('img', {alt: m[2], loading: 'lazy', src: '/api/ide/raw?' + new URLSearchParams({id: root?.id ?? '', path: decoded(local(m[3]))})}) : m[5] !== undefined ? link(inline(m[4], from), m[5]) : m[6] !== undefined ? el('strong', {}, ...inline(m[6], from)) : m[7] !== undefined ? el('del', {}, ...inline(m[7], from)) : m[8] !== undefined ? el('em', {}, ...inline(m[8], from)) : link([m[9]], m[9]));
 }
 return [...out, text.slice(at)].filter(x => x !== '');
}
function markdown(text, from) {
 const out = [], lines = text.split(/\r?\n/), cells = l => l.trim().replace(/^\||\|$/g, '').split('|').map(c => c.trim()); let para = [];
 const flush = () => { if (para.length) out.push(el('p', {}, ...inline(para.join('\n'), from))); para = []; };
 for (let i = 0; i < lines.length; i++) {
  const line = lines[i]; let m;
  if ((m = /^\s*(`{3,}|~{3,})(.*)/.exec(line))) { flush(); const body = []; while (++i < lines.length && !lines[i].trim().startsWith(m[1])) body.push(lines[i]); out.push(el('pre', {}, el('code', {textContent: body.join('\n')}))); }
  else if (!line.trim()) flush();
  else if ((m = /^(#{1,6})\s+(.*?)\s*#*$/.exec(line))) { flush(); out.push(el('h' + m[1].length, {}, ...inline(m[2], from))); }
  else if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) { flush(); out.push(el('hr')); }
  else if (line.includes('|') && /^\s*\|?\s*:?-{2,}[-:|\s]*$/.test(lines[i + 1] ?? '')) { flush(); const rows = [cells(line)]; i += 2; for (; i < lines.length && lines[i].includes('|'); i++) rows.push(cells(lines[i])); i--; out.push(el('table', {}, ...rows.map((r, n) => el('tr', {}, ...r.map(c => el(n ? 'td' : 'th', {}, ...inline(c, from))))))); }
  else if (/^\s*>/.test(line)) { flush(); const body = [line]; while (/^\s*>/.test(lines[i + 1] ?? '')) body.push(lines[++i]); out.push(el('blockquote', {}, ...markdown(body.map(l => l.replace(/^\s*> ?/, '')).join('\n'), from))); }
  else if ((m = /^(\s*)([-*+]|\d+[.)])\s+(.*)/.exec(line))) {
   flush(); const stack = [];
   for (; i < lines.length; i++) {
    const item = /^(\s*)([-*+]|\d+[.)])\s+(.*)/.exec(lines[i]);
    if (!item) { if (lines[i].trim() && /^\s/.test(lines[i]) && stack.length) { stack.at(-1).list.lastElementChild.append(' ', ...inline(lines[i].trim(), from)); continue; } if (!lines[i].trim() && /^\s*([-*+]|\d+[.)])\s/.test(lines[i + 1] ?? '')) continue; i--; break; }
    const depth = item[1].length; while (stack.length > 1 && depth < stack.at(-1).depth) stack.pop();
    if (!stack.length || depth > stack.at(-1).depth + 1) { const list = el(/\d/.test(item[2]) ? 'ol' : 'ul'); if (stack.length) stack.at(-1).list.lastElementChild.append(list); else out.push(list); stack.push({list, depth}); }
    const task = /^\[([ xX])\]\s+(.*)/.exec(item[3]); stack.at(-1).list.append(el('li', {}, ...(task ? [el('input', {type: 'checkbox', checked: task[1] !== ' ', disabled: true}), ' ', ...inline(task[2], from)] : inline(item[3], from))));
   }
  } else para.push(line);
 }
 flush(); return out;
}
function drawPreview(path) {
 const doc = docs.get(path), box = by('wb-read'); if (!doc) return;
 if (/\.svg$/i.test(path)) { box.replaceChildren(el('img', {src: 'data:image/svg+xml,' + encodeURIComponent(doc.model.getValue()), // never a blob: address, which could run the file's script as this page
   alt: base(path)})); return; }
 const top = box.scrollTop; box.replaceChildren(el('article', {}, ...markdown(doc.model.getValue(), path))); box.scrollTop = top;
}

/* ---------- File tree ---------- */
const KINDS = {js: ['JS', '#b58900'], mjs: ['JS', '#b58900'], cjs: ['JS', '#b58900'], jsx: ['JS', '#b58900'], ts: ['TS', '#2f74c0'], tsx: ['TS', '#2f74c0'], py: ['PY', '#3a78a8'], json: ['{}', '#a15c00'], html: ['<>', '#d2572b'], css: ['#', '#3b6fd4'], md: ['M', '#4d7f9e'], yaml: ['Y', '#a5422f'], yml: ['Y', '#a5422f'], toml: ['T', '#a5422f'], sh: ['$', '#3f8f4f'], bat: ['$', '#3f8f4f'], ps1: ['$', '#3f8f4f'], sql: ['DB', '#8a5bb5'], java: ['J', '#b5502b'], go: ['GO', '#2b93ad'], rs: ['RS', '#a45a35'], c: ['C', '#5b6fb5'], cpp: ['C+', '#5b6fb5'], cs: ['C#', '#6a4fb0'], php: ['P', '#6a6fb0'], png: ['▧', '#3f8f6f'], jpg: ['▧', '#3f8f6f'], svg: ['▧', '#3f8f6f'], gif: ['▧', '#3f8f6f'], webp: ['▧', '#3f8f6f'], docx: ['W', '#2b579a'], xlsx: ['X', '#217346'], pdf: ['PDF', '#b5302b'], csv: ['≡', '#217346'], txt: ['≡', '']};
function kind(path) { const [text, color] = KINDS[path.split('.').at(-1).toLowerCase()] ?? ['·', '']; const s = el('span', {className: 'wb-kind', textContent: text, aria: {hidden: true}}); if (color) s.style.setProperty('--k', color); return s; }
const branches = new Map(); let opened = new Set(), picked = '', gitState = null, marks = new Map();
async function readDir(path) { const {entries, more} = await get('tree', {path}); branches.set(path, entries); entries.more = more; }
const refreshTree = guard(async () => {
 if (!root) return drawTree();
 const from = root; await readDir('');
 await Promise.all([...opened].map(p => readDir(p).catch(() => { opened.delete(p); branches.delete(p); }))); if (from === root) drawTree();
});
const toggleDir = guard(async path => { if (opened.has(path)) opened.delete(path); else { await readDir(path); opened.add(path); } drawTree(); });
function drawTree() {
 const view = by('wb-files'), list = view.querySelector('.wb-scroll'), top = list?.scrollTop ?? 0, focused = list?.contains(document.activeElement);
 if (!root) { view.replaceChildren(el('div', {className: 'wb-head'}, el('h2', {textContent: 'Tệp'})), el('div', {className: 'wb-pad'}, el('p', {textContent: 'Chưa mở thư mục nào.'}), el('button', {type: 'button', className: 'go', textContent: 'Mở thư mục', onclick: () => run('open')}))); return; }
 const rows = [], walk = (path, depth) => { for (const e of branches.get(path) ?? []) { const full = path ? path + '/' + e.name : e.name; rows.push([full, e, depth]); if (e.dir && opened.has(full)) walk(full, depth + 1); } const {more} = branches.get(path) ?? {}; if (more) rows.push([path + '/…', {name: `và ${more} mục nữa, không hiện hết`, dir: false, note: true}, depth]); };
 walk('', 0);
 const body = el('div', {className: 'wb-scroll', role: 'tree', tabIndex: 0, ...dropZone(''), aria: {label: 'Tệp trong ' + root.name}, onkeydown: treeKeys, oncontextmenu: e => { if (e.target === body) menu(e, treeMenu('', true)); }}, ...rows.map(([path, e, depth]) => {
  if (e.note) { const n = el('div', {className: 'wb-row dim', textContent: e.name}); n.style.setProperty('--in', 12 + depth * 13 + 'px'); return n; }
  const state = marks.get(path), row = el('div', {className: 'wb-row' + (e.dim ? ' dim' : ''), role: 'treeitem', title: path, data: {path}, draggable: true, ondragstart: ev => { ev.dataTransfer.setData('text/x-office-path', path); ev.dataTransfer.effectAllowed = 'move'; }, ...(e.dir ? dropZone(path) : {}), aria: {selected: path === picked, level: depth + 1, ...(e.dir ? {expanded: opened.has(path)} : {})},
   onclick: () => { picked = path; if (e.dir) toggleDir(path); else { drawTree(); openFile(path); } }, oncontextmenu: ev => { picked = path; drawTree(); menu(ev, treeMenu(path, e.dir)); }});
  if (e.dir) row.innerHTML = svg('chevron').replace('class="icon"', 'class="icon chev"'); else row.append(kind(path));
  row.style.setProperty('--in', 8 + depth * 13 + 'px'); row.append(el('span', {className: 'name' + (state ? ' s-' + state : ''), textContent: e.name}), state && !e.dir ? el('span', {className: 'wb-state s-' + state, textContent: state}) : ''); return row;
 }), rows.length ? '' : el('p', {className: 'wb-empty', textContent: 'Thư mục trống.'}));
 view.replaceChildren(el('div', {className: 'wb-head'}, el('h2', {textContent: root.name, title: root.path}), icon('plus', 'Tệp mới', () => makeEntry(false)), icon('folder', 'Thư mục mới', () => makeEntry(true)), icon('refresh', 'Tải lại', refreshTree), icon('menu', 'Đổi thư mục', () => run('open'))), body);
 body.scrollTop = top; if (focused) body.focus({preventScroll: true});
}
const dropZone = folder => ({ondragover: e => { if (e.dataTransfer.types.includes('text/x-office-path')) { e.preventDefault(); e.stopPropagation(); e.currentTarget.classList.add('drop'); } }, ondragleave: e => e.currentTarget.classList.remove('drop'),
 ondrop: e => { const path = e.dataTransfer.getData('text/x-office-path'); e.currentTarget.classList.remove('drop'); if (!path) return; e.preventDefault(); e.stopPropagation(); const to = (folder ? folder + '/' : '') + base(path); if (to !== path && folder !== path && !folder.startsWith(path + '/')) moveEntry(path, to); }});
function treeKeys(e) {
 const rows = [...e.currentTarget.querySelectorAll('.wb-row')], n = rows.findIndex(r => r.dataset.path === picked), row = rows[n], open = row?.getAttribute('aria-expanded');
 const go = r => { if (!r) return; picked = r.dataset.path; drawTree(); by('wb-files').querySelector('[aria-selected=true]')?.scrollIntoView({block: 'nearest'}); };
 if (e.key === 'ArrowDown') go(rows[n + 1]); else if (e.key === 'ArrowUp') go(rows[Math.max(0, n - 1)]);
 else if (e.key === 'ArrowRight' && open === 'false' || e.key === 'ArrowLeft' && open === 'true') toggleDir(picked);
 else if (e.key === 'ArrowLeft' && row) go(rows.find(r => r.dataset.path === dir(picked)));
 else if (e.key === 'Enter' && row) row.click(); else if (e.key === 'F2' && row) renameEntry(picked); else if (e.key === 'Delete' && row) deleteEntry(picked); else return;
 e.preventDefault(); e.stopPropagation();
}
const treeMenu = (path, folder) => [folder && ['Tệp mới…', () => makeEntry(false, path)], folder && ['Thư mục mới…', () => makeEntry(true, path)], folder && ['Tìm trong thư mục này', () => { side('search'); by('wb-include').value = path; by('wb-query').focus(); }], folder && path && '-', path && ['Đổi tên hoặc di chuyển…', () => renameEntry(path), 'F2'], path && ['Nhân bản', () => duplicate(path)], path && !folder && ['Lịch sử tệp này', () => quick('history', '', path)], path && ['Xóa', () => deleteEntry(path), 'Delete'], path && '-', path && ['Chép đường dẫn', () => copy(root.path + (root.path.includes('\\') ? '\\' + path.replaceAll('/', '\\') : '/' + path))], path && ['Chép đường dẫn trong dự án', () => copy(path)]];
function parentOf() { const row = by('wb-files').querySelector('[aria-selected=true]'); return row?.hasAttribute('aria-expanded') ? picked : dir(picked); }
const makeEntry = guard(async (folder, where = parentOf()) => {
 const start = where ? where + '/' : '', path = await ask({title: folder ? 'Thư mục mới' : 'Tệp mới', text: 'Có thể gõ kèm thư mục con, ví dụ src/ten-tep.js', value: start, select: [start.length, start.length], actions: [['ok', 'Tạo']]});
 if (!path || path === start) return; await call('create', {path, dir: folder});
 for (let p = folder ? path : dir(path); p; p = dir(p)) opened.add(p); picked = path; await refreshTree(); refreshGit(); if (!folder) openFile(path);
});
const renameEntry = guard(async path => {
 const at = path.length - base(path).length, dot = base(path).lastIndexOf('.'), to = await ask({title: 'Đổi tên hoặc di chuyển', value: path, select: [at, dot > 0 ? at + dot : path.length], actions: [['ok', 'Đổi']]});
 if (to && to !== path) await moveEntry(path, to);
});
const moveEntry = guard(async (path, to) => {
 const affected = tabs.filter(t => t.path === path || t.path.startsWith(path + '/'));
 if (affected.some(t => isDirty(docs.get(t.path)))) throw new Failed('Hãy lưu tệp trước khi đổi tên.');
 await call('move', {from: path, to}); const again = affected.filter(t => t.kind === 'file').map(t => to + t.path.slice(path.length)); await closeAll(affected); forgetUnder(path);
 for (const p of again) await openFile(p); if (opened.delete(path)) opened.add(to); branches.delete(path); learned = null; learnProject(); picked = to; await refreshTree(); refreshGit();
});
const duplicate = guard(async path => { const name = base(path), dot = name.lastIndexOf('.'), start = path.slice(0, path.length - name.length) + (dot > 0 ? name.slice(0, dot) : name), end = dot > 0 ? name.slice(dot) : ''; const to = await ask({title: 'Nhân bản ' + name, value: start + ' - bản sao' + end, actions: [['ok', 'Tạo bản sao']]}); if (to) { await call('copy', {from: path, to}); await refreshTree(); refreshGit(); } });
const deleteEntry = guard(async path => {
 if (!await ask({title: 'Xóa ' + base(path) + '?', text: 'Lấy lại được bằng lệnh Khôi phục tệp đã xóa.', actions: [['ok', 'Xóa']]})) return;
 const doc = docs.get(path), inside = [...docs.values()].filter(d => d.path.startsWith(path + '/') && isDirty(d));
 if (inside.length) { for (const d of inside) if (!await save(d)) return; }
 await call('remove', {path, text: isDirty(doc) ? doc.model.getValue() : undefined}); for (const t of tabs.filter(t => t.path === path || t.path.startsWith(path + '/'))) await close(t, true); forgetUnder(path); opened.delete(path); picked = dir(path); await refreshTree(); refreshGit(); say('Đã xóa ' + path);
});
async function reveal(path) {
 if (!path || !root || docs.get(path)?.untitled) return; picked = path;
 for (let p = dir(path); p; p = dir(p)) if (!opened.has(p)) { try { await readDir(p); opened.add(p); } catch { return; } }
 drawTree(); by('wb-files').querySelector('[aria-selected=true]')?.scrollIntoView({block: 'nearest'});
}

/* ---------- Search ---------- */
const flags = {case: false, word: false, regex: false}; let searching = null, searchTimer = 0;
by('wb-search').append(el('div', {className: 'wb-head'}, el('h2', {textContent: 'Tìm trong dự án'})), el('div', {className: 'wb-pad'},
 el('div', {className: 'wb-find'}, el('input', {id: 'wb-query', type: 'text', placeholder: 'Nội dung cần tìm', aria: {label: 'Nội dung cần tìm'}, oninput: () => { clearTimeout(searchTimer); searchTimer = setTimeout(search, 300); }, onkeydown: e => { if (e.key === 'Enter') search(); }}),
  ...[['case', 'Aa', 'Phân biệt hoa thường'], ['word', 'ab', 'Khớp cả từ'], ['regex', '.*', 'Biểu thức chính quy']].map(([id, text, title]) => el('button', {type: 'button', textContent: text, title, aria: {pressed: false, label: title}, onclick: e => { flags[id] = !flags[id]; e.target.setAttribute('aria-pressed', flags[id]); search(); }}))),
 el('div', {className: 'wb-find'}, el('input', {id: 'wb-replace', type: 'text', placeholder: 'Thay bằng', aria: {label: 'Thay bằng'}}), el('button', {type: 'button', id: 'wb-replace-all', textContent: 'Thay hết', disabled: true, onclick: () => replaceIn(found.map(r => r.path))})),
 el('input', {id: 'wb-include', type: 'text', placeholder: 'Chỉ trong, ví dụ src, *.py', aria: {label: 'Chỉ tìm trong'}, onchange: () => search()}), el('input', {id: 'wb-exclude', type: 'text', placeholder: 'Trừ, ví dụ *.min.js, docs', aria: {label: 'Không tìm trong'}, onchange: () => search()}), el('p', {id: 'wb-found', role: 'status'})), el('div', {className: 'wb-scroll', id: 'wb-hits'}));
let found = [], cut = false;
const replaceIn = guard(async paths => {
 const q = by('wb-query').value, replacement = by('wb-replace').value, total = found.filter(r => paths.includes(r.path)).reduce((n, r) => n + r.matches.length, 0);
 const dirty = [...docs.values()].filter(d => paths.includes(d.path) && isDirty(d));
 if (!await ask({title: `Thay ${cut ? 'mọi chỗ khớp' : total + ' chỗ'} trong ${paths.length} tệp?`, text: `"${q}" thành "${replacement}"` + (dirty.length ? `\n${dirty.length} tệp chưa lưu sẽ được lưu trước.` : '') + '\nBản cũ lấy lại được bằng lệnh Khôi phục tệp đã xóa.', actions: [['ok', 'Thay']]})) return;
 for (const d of dirty) if (!await save(d)) return;
 const done = await call('replace', {q, replacement, paths, ...flags}); await Promise.all([...docs.values()].map(d => reload(d))); await search(); refreshGit(); say(`Đã thay ${done.count} chỗ trong ${done.files} tệp.` + (done.skipped ? ` Bỏ qua ${done.skipped} tệp không phải UTF-8 hoặc vừa thay đổi.` : ''));
});
const search = guard(async () => {
 found = []; by('wb-replace-all').disabled = true;
 clearTimeout(searchTimer); searching?.abort(); const q = by('wb-query').value, note = by('wb-found'), hits = by('wb-hits');
 if (!q || !root) { hits.replaceChildren(); note.textContent = root ? '' : 'Hãy mở thư mục trước.'; return; }
 searching = new AbortController(); note.textContent = 'Đang tìm…'; let data;
 try { data = await get('search', {q, include: by('wb-include').value, exclude: by('wb-exclude').value, ...Object.fromEntries(Object.entries(flags).map(([k, v]) => [k, v ? '1' : '']))}, searching.signal); }
 catch (e) { if (e.name === 'AbortError') return; hits.replaceChildren(); note.textContent = e.message; return; }
 found = data.results; cut = Boolean(data.cut); by('wb-replace-all').disabled = !found.length;
 const total = data.results.reduce((n, r) => n + r.matches.length, 0);
 note.textContent = total ? `${total} kết quả trong ${data.results.length} tệp` + (data.cut ? ', đã dừng bớt. Hãy tìm cụ thể hơn.' : '') : 'Không tìm thấy.'; if (data.large) note.textContent += ` Bỏ qua ${data.large} tệp lớn hơn 5 MB.`;
 hits.replaceChildren(...data.results.map(r => el('details', {open: data.results.length < 60}, el('summary', {className: 'wb-row', title: r.path}, kind(r.path), el('span', {className: 'name', textContent: base(r.path)}), el('small', {textContent: dir(r.path)}), el('span', {textContent: r.matches.length}), icon('check', 'Thay trong tệp này', e => { e.preventDefault(); e.stopPropagation(); replaceIn([r.path]); })),
  ...r.matches.map(m => el('div', {className: 'wb-row wb-hit', tabIndex: 0, title: 'Dòng ' + m.line, onclick: () => openFile(r.path, m), onkeydown: e => { if (e.key === 'Enter') openFile(r.path, m); }}, el('span', {className: 'name'}, (m.before.length > 12 ? '…' : '') + m.before.slice(-12), el('mark', {textContent: m.hit}), m.after))))));
 for (const row of hits.querySelectorAll('.wb-hit')) row.style.setProperty('--in', '30px');
});

/* ---------- Git ---------- */
let gitTurn = 0, message = ''; const keepMessage = () => store('message:' + root.path, message);
const refreshGit = guard(async () => { if (!root) return; const turn = ++gitTurn, state = await get('git'); if (turn === gitTurn) setGit(state); });
function setGit(state) {
 gitTurn++; gitState = state; marks = new Map();
 for (const c of [...state.staged ?? [], ...state.changed ?? []]) { marks.set(c.path, c.state); for (let p = dir(c.path); p; p = dir(p)) if (!marks.has(p)) marks.set(p, 'M'); }
 const n = new Set([...state.staged ?? [], ...state.changed ?? []].map(c => c.path)).size; by('wb-count').hidden = !n; by('wb-count').textContent = n > 99 ? '99+' : n;
 const b = by('st-branch'); b.hidden = !state.repo; b.innerHTML = svg('branch'); b.append(state.repo ? state.branch + (state.behind ? ' ↓' + state.behind : '') + (state.ahead ? ' ↑' + state.ahead : '') : '');
 drawTree(); drawGit(); if (action0 !== gitSign()) { action0 = gitSign(); for (const d of docs.values()) d.base = undefined; } markSoon();
}
// Git works on what is on disk, so unsaved tabs are settled first.
async function settle(action) {
 const dirty = [...docs.values()].filter(d => !d.untitled && !onlyGone(d) && isDirty(d)); if (!dirty.length || !['stage', 'commit', 'checkout', 'track', 'branch', 'merge', 'pull', 'continue', 'stash', 'unstash'].includes(action)) return true;
 const choice = await ask({title: `Lưu ${dirty.length} tệp trước khi tiếp tục?`, text: dirty.map(d => d.path).join('\n') + '\n\nGit chỉ thấy phần đã lưu.', actions: [['save', 'Lưu rồi tiếp tục'], ['skip', 'Bỏ qua phần chưa lưu']]});
 if (choice === 'save') { for (const d of dirty) if (!await save(d)) return false; } return Boolean(choice);
}
const git = guard(async (action, body = {}, done = '', settled = false) => {
 if (!settled && !await settle(action)) return false; say('Đang chạy Git…');
 try { setGit(await call('git', {action, ...body})); } catch (e) { say(''); if (e.code === 'git') { await ask({title: 'Git không làm được', text: e.message, actions: [['ok', 'Đã hiểu']]}); refreshGit(); return false; } throw e; }
 say(done); await Promise.all([...docs.values()].map(doc => reload(doc))); if (active?.kind === 'diff') await show(active); return true; });
const pull = guard(async () => {
 let mode = ''; if (gitState?.ahead) { await git('fetch'); if (gitState.ahead && gitState.behind) { mode = await ask({title: 'Hai bên đều có commit mới', text: `Máy này có ${gitState.ahead} commit chưa đẩy, trên kho có ${gitState.behind} commit chưa lấy về.\n\nGộp giữ nguyên lịch sử và thêm một commit gộp. Rebase xếp commit của bạn lên trên.`, actions: [['merge', 'Gộp'], ['rebase', 'Rebase']]}); if (!mode) return; } }
 if (await git('pull', {mode}, 'Đã lấy về.') && gitState.doing) { side('git'); say('Có xung đột cần xử lý.', true); }
});
function changes(title, items, staged) {
 if (!items.length) return [];
 const paths = items.map(i => i.path), drop = async list => { if (await ask({title: list.length > 1 ? 'Bỏ thay đổi trong ' + list.length + ' tệp?' : 'Bỏ thay đổi trong ' + base(list[0]) + '?', text: 'Tệp trở về bản trước đó. Lấy lại bản đang có bằng lệnh Khôi phục tệp đã xóa.', actions: [['ok', 'Bỏ thay đổi']]})) { const open = list.map(p => docs.get(p)).filter(Boolean); for (const d of open) if (isDirty(d) && !await save(d)) return; if (await git('discard', {paths: list}, 'Đã bỏ thay đổi.')) for (const d of open) if (docs.get(d.path) === d) await reload(d, true); } };
 return [el('div', {className: 'wb-group'}, el('span', {textContent: `${title} (${items.length})`}), staged ? icon('minus', 'Bỏ chọn tất cả', () => git('unstage', {paths})) : icon('undo', 'Bỏ mọi thay đổi', () => drop(paths)), !staged && icon('plus', 'Chọn tất cả', () => git('stage', {paths}))),
  ...items.map(i => el('div', {className: 'wb-row', tabIndex: 0, title: i.path, onclick: () => openDiff(i, staged ? 'staged' : 'work'), onkeydown: e => { if (e.key === 'Enter' && e.target === e.currentTarget) openDiff(i, staged ? 'staged' : 'work'); }}, kind(i.path), el('span', {className: 'name', textContent: base(i.path)}), el('small', {textContent: dir(i.path)}),
   el('span', {className: 'acts', onclick: e => e.stopPropagation()}, icon('files', 'Mở tệp', () => openFile(i.path), {disabled: i.state === 'D'}), staged ? icon('minus', 'Bỏ chọn', () => git('unstage', {paths: i.from ? [i.path, i.from] : [i.path]})) : icon('undo', 'Bỏ thay đổi', () => drop([i.path])), !staged && icon('plus', 'Chọn để commit', () => git('stage', {paths: [i.path]}))), el('span', {className: 'wb-state s-' + i.state, textContent: i.state, title: {M: 'Đã sửa', A: 'Mới', U: 'Chưa theo dõi', D: 'Đã xóa', R: 'Đổi tên', '!': 'Xung đột'}[i.state] ?? ''})))];
}
function drawGit() {
 const view = by('wb-git'), s = gitState, typing = document.activeElement?.id === 'wb-message' ? [document.activeElement.selectionStart, document.activeElement.selectionEnd] : null, history = view.querySelector('details')?.open;
 const head = el('div', {className: 'wb-head'}, el('h2', {textContent: 'Git'}), s?.repo && icon('refresh', 'Tải lại', refreshGit), s?.repo && icon('menu', 'Thao tác khác', e => menu(e, [['Lấy về (pull)', pull], ['Đẩy lên (push)', () => git('push', {}, 'Đã đẩy lên.')], ['Kiểm tra bản mới (fetch)', () => git('fetch', {}, 'Đã kiểm tra.')], '-', ['Đổi nhánh…', () => run('branch')], ['Tạo nhánh mới…', () => run('new-branch')], ['Gộp nhánh khác vào đây…', () => run('merge')], '-', ['Cất tạm thay đổi (stash)', () => git('stash', {}, 'Đã cất tạm.')], s.stashes > 0 && [`Lấy lại phần đã cất (${s.stashes})`, () => git('unstash', {}, 'Đã lấy lại.')], ['Sửa commit cuối bằng thay đổi đã chọn…', () => run('amend')], ['Hoàn tác commit cuối, giữ thay đổi', () => run('undo-commit')]])));
 if (!s?.repo) { view.replaceChildren(head, el('div', {className: 'wb-pad'}, el('p', {textContent: !root ? 'Hãy mở thư mục trước.' : s?.git === false ? 'Chưa có Git trên máy. Tải ở git-scm.com, cài rồi mở lại AI Office.' : s ? 'Thư mục này chưa dùng Git.' : 'Đang đọc…'}), s?.git && el('button', {type: 'button', className: 'go', textContent: 'Tạo kho Git', onclick: () => git('init', {}, 'Đã tạo kho Git.')}))); return; }
 const all = !s.staged.length, clean = all && !s.changed.length;
 const commit = guard(async () => { const text = message; if (!text.trim()) { say('Hãy viết nội dung commit.', true); by('wb-message').focus(); return; } if (!await settle('commit')) return; const now = await get('git'); if (!now.staged.length && !await git('stage', {paths: now.changed.map(c => c.path)}, '', true)) return; if (await git('commit', {message: text}, 'Đã commit.', true)) { message = aiNotes = ''; keepMessage(); drawGit(); if (history) loadLog(view.querySelector('details')); } });
 if (s.doing === 'merge' && !message) message = s.message;
 const clash = s.changed.filter(c => c.state === '!'), rebase = s.doing === 'rebase', name = {merge: 'Đang gộp nhánh', rebase: 'Đang rebase', 'cherry-pick': 'Đang cherry-pick', revert: 'Đang hoàn tác commit'}[s.doing];
 const sides = [['ours', rebase ? 'Lấy bản của nhánh gốc' : 'Giữ bản của nhánh này'], ['theirs', rebase ? 'Lấy bản của commit đang chuyển' : 'Lấy bản của nhánh kia']];
 const doing = s.doing && el('div', {className: 'wb-pad wb-doing'}, el('strong', {textContent: name}), el('p', {textContent: clash.length ? `${clash.length} tệp bị xung đột. Mở từng tệp để chọn, hoặc bấm phải vào tệp để lấy hẳn một bản.` : s.doing === 'merge' ? 'Hết xung đột. Commit để hoàn tất.' : 'Hết xung đột. Bấm Tiếp tục để hoàn tất.'}),
  el('div', {className: 'row'}, s.doing !== 'merge' && el('button', {type: 'button', className: 'line', disabled: clash.length > 0, textContent: 'Tiếp tục', onclick: () => git('continue', {}, 'Đã tiếp tục.')}), el('button', {type: 'button', className: 'line', textContent: 'Hủy việc gộp', onclick: async () => { if (await ask({title: 'Hủy việc đang gộp?', text: 'Dự án trở về như trước khi gộp. Phần đã chọn khi xử lý xung đột sẽ mất.', actions: [['ok', 'Hủy việc gộp']]})) { message = ''; git('abort', {}, 'Đã trở về như trước khi gộp.'); } }})));
 const conflicts = clash.length ? [el('div', {className: 'wb-group'}, el('span', {textContent: `Xung đột (${clash.length})`})), ...clash.map(i => el('div', {className: 'wb-row', tabIndex: 0, title: i.path, onclick: () => openFile(i.path), onkeydown: e => { if (e.key === 'Enter') openFile(i.path); }, oncontextmenu: e => menu(e, [...sides.map(([id, label]) => [label, () => git(id, {paths: [i.path]}, 'Đã chọn cho ' + base(i.path))]), '-', ['Đánh dấu đã xử lý', () => resolved(i.path)]])}, kind(i.path), el('span', {className: 'name', textContent: base(i.path)}), el('small', {textContent: dir(i.path)}), el('span', {className: 'acts', onclick: e => e.stopPropagation()}, icon('check', 'Đánh dấu đã xử lý', () => resolved(i.path))), el('span', {className: 'wb-state s-!', textContent: '!'})))] : [];
 const box = el('textarea', {id: 'wb-message', rows: 3, value: message, placeholder: `Nội dung commit trên nhánh ${s.branch}`, aria: {label: 'Nội dung commit'}, oninput: e => { message = e.target.value; keepMessage(); }, onkeydown: e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); commit(); } }});
 const helper = (label, skill) => el('button', {type: 'button', className: 'line', disabled: Boolean(helping) || clean || clash.length > 0, textContent: helping === skill ? 'AI đang đọc…' : label, onclick: () => helpGit(skill)});
 const notes = aiNotes && el('div', {className: 'wb-pad'}, el('div', {className: 'wb-found', role: 'status'}, el('div', {className: 'row'}, el('strong', {textContent: 'AI soát thay đổi'}), el('span', {style: 'flex:1'}), icon('close', 'Đóng', () => { aiNotes = ''; drawGit(); })), el('p', {textContent: aiNotes})));
 const log = el('details', {ontoggle: () => { if (log.open) loadLog(log); }}, el('summary', {className: 'wb-group', textContent: 'Lịch sử', style: 'cursor:pointer'}), el('div'));
 view.replaceChildren(head, doing || '', el('div', {className: 'wb-pad'}, box, el('div', {className: 'row'}, helper('AI viết nội dung', 'commit'), helper('AI soát lỗi', 'changes')), el('button', {type: 'button', className: 'go', disabled: s.doing === 'merge' ? clash.length > 0 : clean || clash.length > 0, textContent: all && !clean ? 'Commit tất cả' : 'Commit', title: key('Ctrl+Enter'), onclick: commit}), (s.ahead || s.behind || !s.upstream) && el('button', {type: 'button', className: 'line', textContent: !s.upstream ? 'Đẩy nhánh này lên' : s.behind ? `Lấy về ${s.behind} commit` : `Đẩy lên ${s.ahead} commit`, onclick: () => s.behind ? pull() : git('push', {}, 'Đã đẩy lên.')})),
  el('div', {className: 'wb-scroll'}, notes, ...conflicts, clean && el('p', {className: 'wb-empty', textContent: 'Không có thay đổi nào.'}), ...changes('Sẽ commit', s.staged, true), ...changes('Thay đổi', s.changed.filter(c => c.state !== '!'), false), log));
 if (history) log.open = true; if (typing) { box.focus(); box.setSelectionRange(...typing); }
}
const MARKS = /^(<{7} |={7}$|>{7} )/m;
const resolved = guard(async path => {
 const doc = docs.get(path); if (doc && isDirty(doc) && !await save(doc)) return; const text = (await get('file', {path}).catch(() => ({}))).text;
 if (text && MARKS.test(text) && !await ask({title: base(path) + ' vẫn còn dấu xung đột', text: 'Trong tệp còn các dòng <<<<<<<, ======= hoặc >>>>>>>.', actions: [['ok', 'Vẫn đánh dấu xong']]})) return;
 await git('stage', {paths: [path]}, 'Đã xử lý ' + base(path));
});
// Each conflict in an open file gets its own choices above it.
function conflictBlocks(model) {
 const blocks = []; let block = null;
 for (let n = 1; n <= model.getLineCount(); n++) {
  const line = model.getLineContent(n);
  if (line.startsWith('<<<<<<< ')) block = {start: n}; else if (block && line.startsWith('||||||| ')) block.base = n; else if (block && line === '=======') block.middle = n;
  else if (block?.middle && line.startsWith('>>>>>>> ')) { blocks.push({...block, end: n}); block = null; }
 }
 return blocks;
}
function watchConflicts() {
 const lines = (model, a, b) => a > b ? '' : model.getValueInRange(new monaco.Range(a, 1, b, model.getLineMaxColumn(b))) + model.getEOL();
 const take = monaco.editor.registerCommand('office.conflict', (_, path, start, side) => {
  const doc = docs.get(path), b = doc && conflictBlocks(doc.model).find(x => x.start === start); if (!b) return;
  const mine = lines(doc.model, b.start + 1, (b.base ?? b.middle) - 1), theirs = lines(doc.model, b.middle + 1, b.end - 1), last = b.end === doc.model.getLineCount();
  doc.model.pushStackElement(); doc.model.pushEditOperations([], [{range: last ? new monaco.Range(b.start, 1, b.end, doc.model.getLineMaxColumn(b.end)) : new monaco.Range(b.start, 1, b.end + 1, 1), text: side === 'both' ? mine + theirs : side === 'mine' ? mine : theirs}], () => null); doc.model.pushStackElement();
  if (!conflictBlocks(doc.model).length) say('Hết xung đột trong tệp này. Lưu lại rồi bấm dấu tích trong mục Git.');
 });
 monaco.languages.registerCodeLensProvider('*', {provideCodeLenses: model => ({lenses: model.uri.scheme !== 'file' ? [] : conflictBlocks(model).flatMap(b => [['mine', 'Giữ phần trên'], ['theirs', 'Lấy phần dưới'], ['both', 'Giữ cả hai']].map(([side, title]) => ({range: new monaco.Range(b.start, 1, b.start, 1), command: {id: 'office.conflict', title, arguments: [model.uri.path.slice(1), b.start, side]}}))), dispose() {}})});
 return take;
}
function commitRow(c) {
 const files = el('div', {hidden: true}), row = el('div', {className: 'wb-row', tabIndex: 0, aria: {expanded: false}, title: `${c.subject}\n${c.author}, ${new Date(c.at * 1000).toLocaleString('vi')}\n${c.id}`, onkeydown: e => { if (e.key === 'Enter') row.click(); }, oncontextmenu: e => menu(e, [['Chép mã commit', () => copy(c.id)], ['Chép nội dung commit', () => copy(c.subject)]]), onclick: guard(async () => {
  if (files.hidden && !files.childElementCount) { const detail = await get('commit', {commit: c.id}); files.replaceChildren(el('p', {className: 'wb-empty', style: 'white-space:pre-wrap', textContent: detail.message + '\n' + c.author + ', ' + new Date(c.at * 1000).toLocaleString('vi')}), ...detail.files.map(f => { const r = el('div', {className: 'wb-row', tabIndex: 0, title: f.path, onclick: () => openCommit(f, c), onkeydown: e => { if (e.key === 'Enter') openCommit(f, c); }}, kind(f.path), el('span', {className: 'name', textContent: base(f.path)}), el('small', {textContent: dir(f.path)}), el('span', {className: 'wb-state s-' + f.state, textContent: f.state})); r.style.setProperty('--in', '26px'); return r; })); }
  files.hidden = !files.hidden; row.setAttribute('aria-expanded', !files.hidden);
 })}, el('span', {className: 'name', textContent: c.subject}), el('small', {textContent: c.short}));
 return el('div', {}, row, files);
}
const openCommit = guard(async (f, c) => { await start(); await show(addTab({kind: 'diff', path: f.path, side: 'commit', commit: c.id, short: c.short})); });
const loadLog = guard(async node => { const {commits} = await get('log'); node.lastElementChild.replaceChildren(...commits.map(c => commitRow(c)), commits.length ? '' : el('p', {className: 'wb-empty', textContent: 'Chưa có commit nào.'})); });

/* ---------- Terminals ---------- */
const terms = new Map(), early = new Map(); let shownTerm = null, panelView = 'term';
const termTheme = () => prefs.dark ? {background: '#1e2227', foreground: '#dfe5ea', cursor: '#7cb1ff', selectionBackground: '#3d4b57'} : {background: '#ffffff', foreground: '#151c28', cursor: '#1b63e0', selectionBackground: '#cfe5da', black: '#151c28', red: '#b42318', green: '#187a45', yellow: '#8a5a00', blue: '#1f5fb8', magenta: '#8a3fa0', cyan: '#0f7285', white: '#6b7772', brightBlack: '#6b7772', brightRed: '#d92d20', brightGreen: '#1f9d62', brightYellow: '#a86f00', brightBlue: '#2f74d0', brightMagenta: '#a653bd', brightCyan: '#168aa0', brightWhite: '#3a4642'};
const bytes = text => Uint8Array.from(atob(text), c => c.charCodeAt(0));
function attach({id, title}) {
 const host = el('div'), view = new window.Terminal({fontFamily: 'Consolas, "Cascadia Mono", ui-monospace, monospace', fontSize: prefs.size - 1, theme: termTheme(), scrollback: 5000, allowProposedApi: true}), fit = new window.FitAddon();
 view.loadAddon(fit); by('wb-terms').append(host); view.open(host);
 const t = {id, title, host, view, fit, seq: 0, ready: false, ended: false}; let typed = '', sending = false;
 view.onData(async data => { if (t.ended) return; typed += data; if (sending) return; sending = true; while (typed) { const now = typed; typed = ''; try { await call('terminal', {action: 'input', term: id, data: now}); } catch (e) { say(e.message, true); } } sending = false; });
 view.onResize(({cols, rows}) => { if (!t.ended) call('terminal', {action: 'resize', term: id, cols, rows}).catch(() => {}); });
 view.attachCustomKeyEventHandler(e => {
  if (e.type === 'keydown' && e.ctrlKey && !e.shiftKey && e.key === 'c' && view.hasSelection()) { copy(view.getSelection()); view.clearSelection(); return false; }
  return !(e.ctrlKey && (e.key === '`' || e.key === 'v' || (e.shiftKey && 'PEFG'.includes(e.key.toUpperCase())))); // the page or the browser handles these
 });
 terms.set(id, t); return t;
}
// Shows what the terminal printed so far, then what arrived meanwhile. Numbers keep each piece from showing twice.
const replay = guard(async t => { t.ready = false; early.set(t.id, early.get(t.id) ?? []); const {chunks, seq, ended} = await call('terminal', {action: 'read', term: t.id}); t.view.reset(); for (const c of chunks) t.view.write(bytes(c)); t.seq = seq; t.ready = true; const late = early.get(t.id); early.delete(t.id); for (const e of late) termEvent(e); if (ended) endTerm(t, 0); });
function termEvent(e) { const t = terms.get(e.term); if (!t?.ready) { early.set(e.term, [...early.get(e.term) ?? [], e].slice(-2000)); return; } if (e.seq > t.seq) { t.seq = e.seq; t.view.write(bytes(e.data)); } }
function endTerm(t, codeNumber, text) { if (t.ended) return; t.ended = true; if (text) t.view.write('\r\n' + text + '\r\n'); else dropTerm(t); if (text) say(text, true); drawPanel(); }
function dropTerm(t) { terms.delete(t.id); t.view.dispose(); t.host.remove(); if (shownTerm === t) { shownTerm = [...terms.values()].at(-1) ?? null; if (!shownTerm && panelView === 'term') by('wb-panel').hidden = true; } drawPanel(); }
// PowerShell refuses npm's .ps1 starters by default, but not the .cmd ones beside them.
const openTerm = guard(async command => {
 if (command && root?.windows) command = command.replace(/^(npm|codex)\b/, '$1.cmd');
 if (!root) { say('Hãy mở thư mục trước.', true); return; }
 await start(); by('wb-panel').hidden = false; panelView = 'term'; by('wb-terms').hidden = false;
 const t = attach(await call('terminal', {action: 'open', cols: 100, rows: 24})); shownTerm = t; await replay(t); drawPanel(); t.view.focus();
 if (command) setTimeout(() => call('terminal', {action: 'input', term: t.id, data: command + '\r'}).catch(() => {}), 700);
});
const closeTerm = t => { if (!t.ended) call('terminal', {action: 'close', term: t.id}).catch(() => {}); t.ended = true; dropTerm(t); };
let fitting = 0; const fitSoon = () => { clearTimeout(fitting); fitting = setTimeout(() => { if (shownTerm && !by('wb-panel').hidden && panelView === 'term') try { shownTerm.fit.fit(); } catch {} }, 60); };
new ResizeObserver(fitSoon).observe(by('wb-terms'));
function drawPanel() {
 const markers = problemList(), tab = (label, on, click, extra) => el('div', {role: 'tab', tabIndex: 0, aria: {selected: on}, onclick: click, onkeydown: e => { if (e.key === 'Enter') click(); }}, label, extra);
 by('wb-ptabs').replaceChildren(...[...terms.values()].map(t => tab(t.title, panelView === 'term' && t === shownTerm, () => { panelView = 'term'; shownTerm = t; drawPanel(); t.view.focus(); }, icon('close', 'Đóng ' + t.title, e => { e.stopPropagation(); closeTerm(t); }, {className: 'wb-icon x'}))), tab(`Vấn đề (${markers.length})`, panelView === 'problems', () => { panelView = 'problems'; drawPanel(); }));
 by('wb-ptools').replaceChildren(icon('plus', 'Terminal mới', () => openTerm()), icon('spark', 'Chạy AI trong terminal', e => menu(e, [['Claude Code', () => openTerm('claude')], ['Codex (GPT)', () => openTerm('codex')], ['Antigravity (Gemini)', () => openTerm('agy')]])), icon('close', 'Ẩn bảng này', () => { by('wb-panel').hidden = true; code?.focus(); }));
 by('wb-terms').hidden = panelView !== 'term'; by('wb-problems').hidden = panelView !== 'problems';
 for (const t of terms.values()) t.host.hidden = t !== shownTerm;
 if (panelView === 'problems') by('wb-problems').replaceChildren(...markers.map(m => el('div', {className: 'wb-row', tabIndex: 0, onclick: () => openFile(m.path, {line: m.startLineNumber, column: m.startColumn})}, el('span', {className: m.severity === 8 ? 's-D' : 's-M', textContent: m.severity === 8 ? 'Lỗi' : 'Cảnh báo'}), el('span', {className: 'name', textContent: m.message}), el('small', {textContent: `${m.path} dòng ${m.startLineNumber}`}))), markers.length ? '' : el('p', {className: 'wb-empty', textContent: 'Chưa thấy lỗi cú pháp trong các tệp đang mở. Đây chỉ là kiểm tra cho JavaScript, TypeScript, JSON, CSS và HTML.'}));
 fitSoon();
}
const problemList = () => monaco ? [...docs.values()].flatMap(d => monaco.editor.getModelMarkers({resource: d.model.uri}).filter(m => m.severity >= 4).map(m => ({...m, path: d.path}))) : [];
const CHECKED = new Set(['javascript', 'typescript', 'json', 'css', 'scss', 'less', 'html', 'python']);
function problems() { const n = problemList().length; by('st-problems').hidden = !n && !CHECKED.has(active?.kind === 'file' && code.getModel()?.getLanguageId()); by('st-problems').textContent = n ? n + ' vấn đề' : 'Không có lỗi cú pháp'; if (!by('wb-panel').hidden) drawPanel(); }
function togglePanel() { const p = by('wb-panel'); if (p.hidden || panelView !== 'term') { panelView = 'term'; if (!terms.size) return openTerm(); p.hidden = false; drawPanel(); shownTerm?.view.focus(); } else { p.hidden = true; code?.focus(); } }

/* ---------- AI ---------- */
// The shared chat page opens beside the code and gets this project and any code sent to it.
let frame = null, chatReady = false, waiting = [];
const post = data => { if (chatReady) frame.contentWindow.postMessage(data, new URL(frame.src).origin); else waiting.push(data); };
addEventListener('message', e => { if (!frame || e.source !== frame.contentWindow || e.origin !== new URL(frame.src).origin ) return; if (e.data?.type === 'ai-office:key') { if (e.data.id === 'escape') { if (active) code?.focus(); else by('wb').querySelector('button').focus(); } else if (Object.hasOwn(COMMANDS, e.data.id)) { window.focus(); run(e.data.id); } return; } if (e.data === 'ai-office:close') { openChat(false); by('wb-chat').focus(); return; } if (e.data !== 'ai-office:ready') return; chatReady = true; by('wb-ai').querySelector('.wb-head').hidden = true;  post({type: 'ai-office:theme', dark: prefs.dark, keys: SHORT, inset: window.windowInset?.() || 0}); if (root) post({type: 'ai-office:project', path: root.path}); for (const d of waiting.splice(0)) post(d); });
const openChat = guard(async (open = true) => {
 by('wb-ai').hidden = !open; prefs.aiOpen = open; keep(); by('wb-chat').setAttribute('aria-pressed', open);
 if (!open || frame) return;
 let state = null; try { state = await (await fetch('/api/local/status')).json(); } catch {}
 const off = by('wb-ai-off'); off.hidden = Boolean(state?.chat) && !window.officePreview;
 if (!off.hidden) { off.replaceChildren(el('p', {textContent: window.officePreview ? 'Bản xem thử không có chat thật. Khi chạy trên máy, chat với Claude, GPT và Gemini hiện ở đây, đọc và sửa được dự án đang mở.' : 'Chat chưa chạy. Mở lại AI Office rồi thử lại.'}), !window.officePreview && el('button', {type: 'button', className: 'line', textContent: 'Thử lại', onclick: () => openChat()})); return; }
 if (frame) return;
 frame = el('iframe', {title: 'Chat với AI', src: state.chatUrl + '#panel', allow: 'clipboard-write; microphone'}); by('wb-ai').append(frame);
});
function selection() {
 const model = active?.kind === 'file' ? code.getModel() : null; if (!model) return null;
 const range = code.getSelection(), some = !range.isEmpty();
 return {doc: docs.get(active.path), model, range: some ? range : model.getFullModelRange(), some, text: some ? model.getValueInRange(range) : model.getValue()};
}
function sendToChat() {
 openChat(); const s = selection(); if (!s?.some) return;
 const fence = s.text.includes('```') ? '~~~' : '```', lines = `${s.range.startLineNumber}-${s.range.endLineNumber}`;
 post({type: 'ai-office:insert', text: `${s.doc.path}, dòng ${lines}:\n${fence}${s.model.getLanguageId()}\n${s.text.replace(/\n$/, '')}\n${fence}\n`});
}
/* Suggestions while typing. Off until turned on, since each one is a paid API call; Alt+\ asks once at any time. */
const FAST = {openai: 'gpt-5.4-mini', anthropic: 'claude-haiku-5-5', gemini: 'gemini-3.5-flash-lite'}, recent = new Map(); let suggestFail = 0;
function suggestCode() {
 const provider = {freeInlineCompletions() {}, async provideInlineCompletions(model, at, context, token) {
  const asked = context.triggerKind === 1, doc = [...docs.values()].find(d => d.model === model), none = {items: []};
  if (!doc || code.getModel() !== model || (!asked && (!prefs.suggest || Date.now() < suggestFail))) return none;
  await Promise.all([window.officeModelSettings?.catalogReady, window.officeAccounts?.ready]);
  const settings = window.officeApiKeys.quickSettings(), account = settings.ready ? {} : window.officeAccounts?.selection() ?? {};
  if (!settings.ready && !asked) { say('AI gợi ý khi gõ cần API key. Thêm key trong mục Kết nối, hoặc bấm Alt+\\ để hỏi từng lần.', true); suggestFail = Date.now() + 60000; return none; }
  if (!settings.ready && !account.accountId) { say('Chưa có AI nào được kết nối.', true); return none; }
  const offset = model.getOffsetAt(at), text = model.getValue(), before = text.slice(Math.max(0, offset - 5500), offset), after = text.slice(offset, offset + 2000), id = doc.path + before + '|' + after;
  if (!asked && !before.trim()) return none;
  if (!recent.has(id)) {
   if (!asked) await new Promise(r => setTimeout(r, 450)); if (token.isCancellationRequested) return none;
   const stop = new AbortController(); token.onCancellationRequested(() => stop.abort()); if (asked) say('AI đang viết tiếp…');
   try {
    const response = await fetch('/api/ai/project-assist', {method: 'POST', redirect: 'error', signal: AbortSignal.any([stop.signal, AbortSignal.timeout(asked ? 120000 : 20000)]), headers: {'Content-Type': 'application/json', ...(!account.accountId && window.officeApiKeys.headers({...settings, model: FAST[settings.provider]}))}, body: JSON.stringify({skill: 'complete', source: before + '⟦CURSOR⟧' + after, path: doc.path.slice(-240), selection: true, model: FAST[settings.provider], ...account})});
    const result = await response.json(); if (!response.ok) throw Error(result.status);
    recent.set(id, result.replacement.replace(/\r?\n/g, model.getEOL())); if (recent.size > 60) recent.delete(recent.keys().next().value); if (asked) say(result.replacement ? '' : 'AI không có gợi ý ở đây.');
   } catch (e) { if (e.name !== 'AbortError') { suggestFail = Date.now() + 60000; say(e.message === 'limited' ? 'Đã hết lượt AI. Tạm dừng gợi ý.' : 'Chưa lấy được gợi ý. Kiểm tra mục Kết nối.', true); } return none; }
  }
  const insertText = recent.get(id); return insertText ? {items: [{insertText, range: new monaco.Range(at.lineNumber, at.column, at.lineNumber, at.column)}]} : none;
 }};
 monaco.languages.registerInlineCompletionsProvider({pattern: '**'}, provider);
}
let asking = null, helping = '', aiNotes = '';
// Reads what is about to be committed. It fills the message box or shows notes; committing stays with the user.
async function helpGit(skill) {
 if (helping || !await settle('commit')) return;
 const at = root, before = message; helping = skill; drawGit();
 try {
  const change = await get('changes');
  if (change.hidden.length) say('Không gửi cho AI: ' + change.hidden.join(', ') + ' (thường chứa khóa bí mật).');
  if (!change.diff.trim()) { say(change.hidden.length ? 'Chỉ còn tệp có thể chứa khóa bí mật, nên không gửi cho AI.' : 'Không có nội dung chữ nào để đọc.', true); return; }
  await Promise.all([window.officeModelSettings?.catalogReady, window.officeAccounts?.ready]);
  const settings = window.officeApiKeys.quickSettings(), account = window.officeAccounts?.selection() ?? {};
  const response = await fetch('/api/ai/project-assist', {method: 'POST', redirect: 'error', signal: AbortSignal.timeout(120000), headers: {'Content-Type': 'application/json', ...(!account.accountId && window.officeApiKeys.headers(settings))}, body: JSON.stringify({skill, source: change.diff, path: 'diff', request: skill === 'commit' ? change.subjects.map(t => t.slice(0, 80)).join('\n').slice(0, 400) : '', model: settings.model, ...account})});
  const result = await response.json(); if (root !== at) return;
  if (!response.ok) { say(['missing', 'account_missing', 'rejected', 'model_unavailable'].includes(result.status) ? 'Chưa dùng được AI. Kiểm tra trong mục Kết nối.' : result.status === 'limited' ? 'Đã hết lượt AI. Thử lại sau.' : 'AI chưa trả lời được. Thử lại sau.', true); return; }
  if (skill === 'changes') aiNotes = result.summary + (change.cut ? '\n\nThay đổi quá dài nên AI chỉ đọc phần đầu.' : '');
  else if (!result.replacement.trim()) say('AI không viết được nội dung.', true);
  else if (message !== before) say('Bạn đã viết nội dung trong lúc AI làm, nên giữ bản của bạn.');
  else { message = result.replacement.trim(); keepMessage(); if (change.cut) say('Thay đổi quá dài nên AI chỉ đọc phần đầu. Hãy xem lại nội dung.'); }
 } catch (e) { say(e.name === 'TimeoutError' ? 'AI trả lời quá lâu. Thử lại sau.' : e.message || 'Kết nối gián đoạn.', true); } finally { helping = ''; drawGit(); }
}
function closeAsk() { asking?.abort?.abort(); asking?.box.remove(); asking = null; }
function askAI(skill) {
 const s = selection(); if (!s) { say('Mở một tệp trước.', true); return; }
 closeAsk(); const limit = skill === 'edit' ? 12000 : 40000, out = el('div', {className: 'out', hidden: true, tabIndex: 0}), note = el('span', {className: 'wb-note', role: 'status'});
 const what = s.some ? `dòng ${s.range.startLineNumber}-${s.range.endLineNumber}` : 'cả tệp', input = el('textarea', {placeholder: `Muốn sửa gì ở ${what}? Enter để chạy`, maxLength: 400, aria: {label: 'Yêu cầu sửa'}, hidden: skill !== 'edit'});
 const go = el('button', {type: 'button', className: 'go', textContent: 'Chạy'}), stop = icon('close', 'Đóng', () => { closeAsk(); code.focus(); });
 const pick = el('span', {}, ...[['edit', 'Sửa'], ['explain', 'Giải thích'], ['review', 'Tìm lỗi']].map(([id, label]) => el('button', {type: 'button', textContent: label, aria: {pressed: id === skill}, onclick: () => askAI(id)})));
 const box = el('div', {className: 'wb-float wb-ask', role: 'dialog', aria: {label: 'Trợ lý AI cho đoạn mã'}, onkeydown: e => { if (e.key === 'Escape') { e.stopPropagation(); closeAsk(); code.focus(); } }}, el('div', {className: 'row'}, pick, el('span', {style: 'flex:1'}), stop), input, out, el('div', {className: 'row'}, note, el('span', {style: 'flex:1'}), go));
 note.textContent = 'Gửi ' + what + ' tới AI đã kết nối.'; const mine = asking = {box, abort: null}; stage.append(box);
 const work = async () => {
  const request = skill === 'edit' ? input.value.trim() : ''; if (skill === 'edit' && !request) { input.focus(); return; }
  if (s.text.length > limit) { note.textContent = `Bôi đen đoạn ngắn hơn ${limit.toLocaleString('vi')} ký tự rồi thử lại.`; return; }
  if (!s.text.trim()) { note.textContent = 'Tệp đang trống. Dùng Chat với AI để viết từ đầu.'; return; }
  const version = s.model.getVersionId(); mine.abort = new AbortController(); go.disabled = true; note.textContent = 'AI đang đọc…';
  try {
   await Promise.all([window.officeModelSettings?.catalogReady, window.officeAccounts?.ready]);
   const settings = window.officeApiKeys.quickSettings(), account = window.officeAccounts?.selection() ?? {};
   const response = await fetch('/api/ai/project-assist', {method: 'POST', redirect: 'error', signal: AbortSignal.any([mine.abort.signal, AbortSignal.timeout(120000)]), headers: {'Content-Type': 'application/json', ...(!account.accountId && window.officeApiKeys.headers(settings))}, body: JSON.stringify({skill, source: s.text, path: s.doc.path.slice(-240), request, selection: s.some, model: settings.model, ...account})});
   const result = await response.json(); if (asking !== mine) return;
   if (!response.ok) { const connect = ['missing', 'account_missing', 'rejected', 'model_unavailable'].includes(result.status); note.textContent = connect ? 'Chưa dùng được AI. Kiểm tra trong mục Kết nối.' : result.status === 'limited' ? 'Đã hết lượt AI. Thử lại sau.' : 'AI chưa trả lời được. Thử lại sau.'; if (connect && !box.querySelector('.line')) go.before(el('button', {type: 'button', className: 'line', textContent: 'Mở Kết nối', onclick: () => window.officeShell.show('settings')})); return; }
   if (skill === 'edit' && result.replacement) {
    if (s.model.isDisposed() || s.model.getVersionId() !== version) { note.textContent = 'Tệp đã đổi trong lúc AI làm. Hãy chạy lại.'; return; }
    const full = s.model.getValue(), a = s.model.getOffsetAt(s.range.getStartPosition()), b = s.model.getOffsetAt(s.range.getEndPosition()), eol = s.model.getEOL();
    closeAsk(); await show(addTab({kind: 'offer', path: s.doc.path, text: full.slice(0, a) + result.replacement.replace(/\r?\n/g, eol) + full.slice(b), version, summary: result.summary})); return;
   }
   out.hidden = false; out.textContent = result.summary; note.textContent = skill === 'edit' ? 'AI không đề xuất thay đổi.' : 'Xong. AI có thể sai, hãy kiểm tra lại.';
  } catch (e) { if (asking === mine && e.name !== 'AbortError') note.textContent = 'Kết nối gián đoạn. Hãy thử lại.'; } finally { go.disabled = false; }
 };
 go.onclick = work; input.onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); work(); } };
 if (skill === 'edit') input.focus(); else { go.focus(); work(); }
}
// The bar above an AI proposal: nothing changes until it is accepted, and accepting can be undone.
function offer() {
 const bar = by('wb-offer'), tab = active; bar.hidden = tab?.kind !== 'offer'; if (bar.hidden) return;
 const finish = async use => { const doc = docs.get(tab.path); if (use && doc) { if (doc.model.getVersionId() !== tab.version) { say('Tệp đã đổi sau khi AI đề xuất. Hãy chạy lại.', true); return; } doc.model.pushStackElement(); doc.model.pushEditOperations([], [{range: doc.model.getFullModelRange(), text: tab.text}], () => null); doc.model.pushStackElement(); } const path = tab.path; await openFile(path); await close(tab, true); if (use) say('Đã đưa vào tệp, chưa lưu. ' + key('Ctrl+Z') + ' để hoàn tác.'); };
 bar.replaceChildren(el('span', {textContent: tab.summary}), el('button', {type: 'button', className: 'go', textContent: 'Dùng bản này', onclick: () => finish(true)}), el('button', {type: 'button', className: 'line', textContent: 'Bỏ', onclick: () => finish(false)}));
}

/* ---------- Commands and quick open ---------- */
const COMMANDS = {
 open: ['Mở thư mục…', () => quick('folders'), 'Ctrl+O'], file: ['Tìm tệp theo tên', () => quick('files'), 'Ctrl+P'], commands: ['Hiện mọi lệnh', () => quick('commands'), 'Ctrl+Shift+P'], new: ['Tệp mới', () => newFile(), 'Alt+N'],
 save: ['Lưu', () => save(docs.get(active?.path)), 'Ctrl+S'], 'save-all': ['Lưu tất cả', async () => { for (const d of [...docs.values()].sort((a, b) => Boolean(a.untitled) - Boolean(b.untitled))) if (isDirty(d) && !onlyGone(d)) await save(d); }, 'Ctrl+Alt+S'], close: ['Đóng tab', () => active && close(active), 'Alt+W'], line: ['Đi tới dòng…', () => quick('line'), 'Ctrl+G'], symbol: ['Đi tới hàm, lớp trong tệp', () => { code.focus(); code.trigger('', 'editor.action.quickOutline'); }, 'Ctrl+Shift+O'],
 files: ['Xem: Tệp', () => side('files'), 'Ctrl+Shift+E'], search: ['Tìm trong dự án', () => { const s = selection(); side('search'); if (s?.some && !s.text.includes('\n')) { by('wb-query').value = s.text; search(); } by('wb-query').select(); }, 'Ctrl+Shift+F'], git: ['Xem: Git', () => side('git'), 'Ctrl+Shift+G'], sidebar: ['Ẩn hoặc hiện thanh bên', () => side(wb.classList.contains('no-side') ? prefs.view : false), 'Ctrl+B'],
 terminal: ['Ẩn hoặc hiện terminal', togglePanel, 'Ctrl+`'], 'new-terminal': ['Terminal mới', () => openTerm()], script: ['Chạy script của dự án (package.json)…', () => quick('scripts')], preview: ['Xem trước Markdown hoặc SVG', () => { if (/\.(md|markdown|svg)$/i.test(active.path)) return show(addTab({kind: 'preview', path: active.path})); say('Chỉ xem trước được Markdown và SVG.', true); }, 'Ctrl+Shift+V'], 'file-history': ['Git: Lịch sử tệp đang mở', () => quick('history', '', active.path)], reopen: ['Mở lại tab vừa đóng', () => { const p = shut.pop(); if (p) openFile(p); }, 'Alt+Shift+T'], back: ['Về tệp trước', () => go(-1), 'Alt+Left'], forward: ['Tới tệp sau', () => go(1), 'Alt+Right'], 'next-tab': ['Tab kế tiếp', () => turn(1), 'Alt+PageDown'], 'last-tab': ['Tab trước đó', () => turn(-1), 'Alt+PageUp'],
 claude: ['Chạy Claude Code trong terminal', () => openTerm('claude')], codex: ['Chạy Codex trong terminal', () => openTerm('codex')], agy: ['Chạy Antigravity (Gemini) trong terminal', () => openTerm('agy')],
 'ai-edit': ['AI: Sửa đoạn đang chọn', () => askAI('edit'), 'Ctrl+K'], 'ai-explain': ['AI: Giải thích', () => askAI('explain')], 'ai-review': ['AI: Tìm lỗi', () => askAI('review')], 'ai-chat': ['AI: Mở chat, gửi kèm đoạn đang chọn', sendToChat, 'Ctrl+L'],
 'ai-next': ['AI: Viết tiếp ở con trỏ (Tab để nhận)', () => { code.focus(); code.trigger('', 'editor.action.inlineSuggest.trigger'); }, 'Alt+\\'], 'ai-typing': ['Bật hoặc tắt AI gợi ý khi gõ (cần API key, tính phí)', () => { change('suggest', !prefs.suggest); suggestFail = 0; say(prefs.suggest ? 'Đã bật AI gợi ý khi gõ. Mỗi gợi ý gửi đoạn code quanh con trỏ tới AI. Bấm Tab để nhận.' : 'Đã tắt AI gợi ý khi gõ.'); }],
 branch: ['Git: Đổi nhánh…', () => quick('branches')], 'new-branch': ['Git: Tạo nhánh mới…', async () => { const name = await ask({title: 'Tạo nhánh mới', value: '', actions: [['ok', 'Tạo']]}); if (name) git('branch', {name}, 'Đã chuyển sang ' + name); }], stash: ['Git: Cất tạm thay đổi (stash)', () => git('stash', {}, 'Đã cất tạm.')], unstash: ['Git: Lấy lại phần đã cất', () => git('unstash', {}, 'Đã lấy lại.')],
 amend: ['Git: Sửa commit cuối…', async () => { const [last] = (await get('log')).commits; if (!last) return; if (gitState.upstream && !gitState.ahead && !await ask({title: 'Commit này đã được đẩy lên', text: 'Sửa nó làm lịch sử trên máy khác với kho, lần đẩy sau sẽ bị từ chối.', actions: [['ok', 'Vẫn sửa']]})) return; const text = await ask({title: 'Sửa commit cuối', text: 'Các thay đổi đã chọn cũng được thêm vào commit này.', value: message.trim() || (await get('commit', {commit: last.id})).message, actions: [['ok', 'Sửa commit']]}); if (text && await git('commit', {message: text, mode: 'amend'}, 'Đã sửa commit cuối.')) { message = ''; keepMessage(); drawGit(); } }],
 'undo-commit': ['Git: Hoàn tác commit cuối, giữ thay đổi', async () => { const [last] = (await get('log')).commits; if (last && await ask({title: 'Hoàn tác commit cuối?', text: `"${last.subject}"\nCác thay đổi vẫn còn trong mục Sẽ commit.` + (gitState.upstream && !gitState.ahead ? '\nCommit này đã được đẩy lên kho nên không nên hoàn tác.' : ''), actions: [['ok', 'Hoàn tác']]})) await git('undo', {}, 'Đã hoàn tác commit cuối.'); }],
 merge: ['Git: Gộp nhánh khác vào nhánh này…', () => quick('merge')], trash: ['Khôi phục tệp đã xóa hoặc đã bị ghi đè…', () => quick('trash')], replace: ['Thay trong dự án', () => { side('search'); by('wb-replace').focus(); }, 'Ctrl+Shift+H'], pull: ['Git: Lấy về (pull)', () => pull()], push: ['Git: Đẩy lên (push)', () => git('push', {}, 'Đã đẩy lên.')],
 format: ['Định dạng lại tệp', () => code.getAction('editor.action.formatDocument')?.run(), 'Shift+Alt+F'], language: ['Đổi ngôn ngữ của tệp', () => quick('languages')],
 theme: ['Nền sáng hoặc tối', () => change('dark', !prefs.dark)], wrap: ['Bật hoặc tắt tự xuống dòng', () => change('wrap', !prefs.wrap), 'Alt+Z'], minimap: ['Bật hoặc tắt bản đồ thu nhỏ', () => change('minimap', !prefs.minimap)], autosave: ['Bật hoặc tắt tự lưu', () => { change('autosave', !prefs.autosave); say(prefs.autosave ? 'Đã bật tự lưu.' : 'Đã tắt tự lưu.'); }], bigger: ['Chữ to hơn', () => change('size', Math.min(28, prefs.size + 1))], smaller: ['Chữ nhỏ hơn', () => change('size', Math.max(9, prefs.size - 1))],
};
const go = by => { const next = trail[step + by]; if (next) { step += by; openFile(next.path); } }, turn = by => tabs.length && show(tabs[(tabs.indexOf(active) + by + tabs.length) % tabs.length]);
const NEEDS_FILE = new Set(['preview', 'file-history', 'ai-next', 'save', 'close', 'line', 'symbol', 'ai-edit', 'ai-explain', 'ai-review', 'format', 'language']);
const run = guard(async id => { await start(); if (NEEDS_FILE.has(id) && !active) { say('Mở một tệp trước.', true); return; } return COMMANDS[id][1](); });
const plain = t => t.normalize('NFD').replace(/\p{M}/gu, '').replace(/đ/gi, 'd').toLowerCase();
// Letters in order, better when they are together, start a word or are in the file name.
function score(text, wanted) {
 if (!wanted) return [1, []]; const hay = plain(text), name = hay.lastIndexOf('/') + 1, whole = hay.indexOf(wanted, name) >= 0 ? hay.indexOf(wanted, name) : hay.indexOf(wanted);
 if (whole >= 0 && hay.length === text.length) return [1000 - text.length + (whole >= name ? 500 : 0) + (whole === name ? 300 : 0), Array.from(wanted, (_, i) => whole + i)];
 let at = -1, points = 0; const spots = []; for (const c of wanted) { if (c === ' ') continue; const n = hay.indexOf(c, at + 1); if (n < 0) return null; points += n === at + 1 ? 8 : /[\s/._-]/.test(hay[n - 1] ?? '/') ? 6 : 0; spots.push(n); at = n; } return [points - text.length / 20, hay.length === text.length ? spots : []];
}
const bold = (text, spots) => spots.length ? Array.from(text, (c, i) => spots.includes(i) ? el('b', {textContent: c}) : c) : [text];
const QUICK = {
 files: {hint: 'Gõ tên tệp. Gõ > để tìm lệnh, : để đi tới dòng', rows: async () => { if (!root) return []; const {files} = await get('files'), recent = tabs.map(t => t.path); return [...new Set([...recent.filter(p => files.includes(p)), ...files])].map(p => ({text: p, view: q => { const n = p.length - base(p).length; return [kind(p), el('span', {}, ...bold(base(p), q.map(i => i - n).filter(i => i >= 0))), el('small', {textContent: dir(p)})]; }, run: () => openFile(p)})); }},
 commands: {hint: 'Gõ tên lệnh', rows: async () => [...Object.entries(COMMANDS).filter(([id]) => id !== 'commands' && (active || !NEEDS_FILE.has(id))).map(([id, [text, , keys]]) => ({text, note: keys && key(keys), run: () => run(id)})), ...(active?.kind === 'file' ? code.getSupportedActions().filter(a => a.label && !a.id.startsWith('office.')).map(a => ({text: a.label, run: () => { code.focus(); a.run(); }})) : [])]},
 line: {hint: 'Số dòng', rows: async () => []},
 branches: {hint: 'Chọn nhánh', rows: async () => (await get('branches')).branches.map(b => ({text: b.name, note: b.current ? 'đang dùng' : b.remote ? 'trên kho, chưa có ở máy' : '', run: () => git(b.remote ? 'track' : 'checkout', {name: b.name}, 'Đã chuyển sang ' + b.name)}))},
 history: {hint: 'Chọn commit để xem thay đổi của tệp', rows: async path => (await get('log', {path})).commits.map(c => ({text: c.subject, note: c.short + ' · ' + new Date(c.at * 1000).toLocaleDateString('vi'), run: () => openCommit({path}, c)}))},
 scripts: {hint: 'Chọn script trong package.json', rows: async () => { const file = await get('file', {path: 'package.json'}).catch(() => null); let all = {}; try { all = JSON.parse(file.text).scripts ?? {}; } catch {} return Object.entries(all).map(([name, does]) => ({text: name, note: does, run: () => openTerm('npm run ' + (/^[\w:.-]+$/.test(name) ? name : JSON.stringify(name)))})); }},
 merge: {hint: 'Chọn nhánh để gộp vào nhánh đang mở', rows: async () => (await get('branches')).branches.filter(b => !b.current).map(b => ({text: b.name, run: async () => { if (await git('merge', {name: b.name}) && !gitState.doing) say('Đã gộp ' + b.name); else if (gitState.doing) { side('git'); say('Có xung đột cần xử lý.', true); } }}))},
 trash: {hint: 'Chọn tệp để lấy lại', rows: async () => (await get('trash')).items.map(i => ({text: i.path, note: new Date(i.at * 1000).toLocaleString('vi'), run: async () => { const doc = docs.get(i.path); if (doc && isDirty(doc) && !await ask({title: 'Thay ' + base(i.path) + ' bằng bản trong thùng rác?', text: 'Phần bạn chưa lưu trong tệp này sẽ mất.', actions: [['ok', 'Thay']]})) return; await call('restore', {from: i.from, path: i.path}); if (doc) await reload(doc, true); await refreshTree(); refreshGit(); say('Đã lấy lại ' + i.path); }}))},
 languages: {hint: 'Chọn ngôn ngữ', rows: async () => monaco.languages.getLanguages().map(l => ({text: l.aliases?.[0] ?? l.id, run: () => monaco.editor.setModelLanguage(code.getModel(), l.id)}))},
 folders: {hint: 'Chọn dự án', rows: async () => [{text: 'Chọn thư mục khác trên máy…', note: 'mở hộp thoại', run: pickFolder}, ...projectRows(await loadProjects())]},
};
const projectRows = list => list.map(p => ({text: p.name, note: p.path, run: () => openRoot(p.path)}));
let quickBox = null;
const closeQuick = () => { quickBox?.remove(); quickBox = null; };
const quick = guard(async (mode, text = '', about) => {
 closeQuick(); let rows = [], at = 0, shownRows = [];
 const input = el('input', {type: 'text', value: text, placeholder: QUICK[mode].hint, role: 'combobox', aria: {label: QUICK[mode].hint, expanded: true, controls: 'wb-quick-list'}}), list = el('ul', {id: 'wb-quick-list', role: 'listbox'}), box = quickBox = el('div', {className: 'wb-float wb-quick'}, input, list); stage.parentElement.append(box); box.style.position = 'absolute'; wb.append(box); input.focus();
 const choose = item => { closeQuick(); if (item) guard(item.run)(); };
 const draw = () => {
  const q = plain(input.value.trim());
  if (mode === 'line') { shownRows = /^\d+$/.test(q) && active?.kind === 'file' ? [{text: 'Đi tới dòng ' + q, run: () => { const line = Math.min(+q || 1, code.getModel().getLineCount()); code.setPosition({lineNumber: line, column: 1}); code.revealLineInCenter(line); code.focus(); }, spots: []}] : []; }
  else shownRows = rows.map((r, n) => { const s = score(r.text, q); return s && {...r, points: q ? s[0] : -n, spots: s[1]}; }).filter(Boolean).sort((a, b) => b.points - a.points).slice(0, 60);
  at = 0; list.replaceChildren(...shownRows.map((r, n) => el('li', {id: 'wb-q' + n, role: 'option', aria: {selected: n === 0}, onpointerdown: e => { e.preventDefault(); choose(r); }}, ...(r.view ? r.view(r.spots) : [el('span', {}, ...bold(r.text, r.spots)), r.note && el('small', {textContent: r.note})]))), shownRows.length || mode === 'line' ? '' : el('li', {textContent: 'Không có mục nào khớp.'}));
 };
 const move = n => { if (!shownRows.length) return; at = (at + n + shownRows.length) % shownRows.length; [...list.children].forEach((li, i) => li.setAttribute('aria-selected', i === at)); list.children[at].scrollIntoView({block: 'nearest'}); input.setAttribute('aria-activedescendant', 'wb-q' + at); };
 input.oninput = () => { const v = input.value; if (mode === 'files' && v.startsWith('>')) return quick('commands', v.slice(1)); if (mode === 'files' && v.startsWith(':')) return quick('line', v.slice(1)); draw(); };
 input.onkeydown = e => { if (e.key === 'ArrowDown') move(1); else if (e.key === 'ArrowUp') move(-1); else if (e.key === 'Enter' && !e.isComposing) choose(shownRows[at]); else if (e.key === 'Escape') { closeQuick(); code?.focus(); } else return; e.preventDefault(); e.stopPropagation(); };
 input.onblur = () => setTimeout(() => { if (quickBox === box && !box.contains(document.activeElement)) closeQuick(); }, 100);
 list.replaceChildren(el('li', {textContent: 'Đang tải…'})); try { rows = await QUICK[mode].rows(about); } catch (e) { if (quickBox === box) list.replaceChildren(el('li', {textContent: e.message})); return; } if (quickBox === box) draw();
});
const SHORT = {'c+p': 'file', 'c+s+p': 'commands', 'c+s': 'save', 'c+a+s': 'save-all', 'c+o': 'open', 'c+b': 'sidebar', 'c+`': 'terminal', 'c+s+e': 'files', 'c+s+f': 'search', 'c+s+h': 'replace', 'c+s+g': 'git', 'a+w': 'close', 'a+n': 'new', 'a+z': 'wrap', 'c+k': 'ai-edit', 'c+l': 'ai-chat', 'c+g': 'line', 'c+s+v': 'preview', 'a+s+t': 'reopen', 'a+arrowleft': 'back', 'a+arrowright': 'forward', 'a+pagedown': 'next-tab', 'a+pageup': 'last-tab', 'a+\\': 'ai-next',
 // A browser tab never passes these on; the app's own window does.
 'c+w': 'close', 'c+n': 'new', 'c+s+t': 'reopen', 'c+tab': 'next-tab', 'c+s+tab': 'last-tab'};
const ownWindow = !matchMedia('(display-mode: browser)').matches; if (ownWindow) for (const [id, keys] of [['close', 'Ctrl+W'], ['new', 'Ctrl+N'], ['reopen', 'Ctrl+Shift+T'], ['next-tab', 'Ctrl+Tab']]) COMMANDS[id][2] = keys;
addEventListener('keydown', e => {
 if (pane.hidden || document.querySelector('dialog[open]')) return;
 const letter = /^Key[A-Z]$/.test(e.code) ? e.code[3].toLowerCase() : e.code === 'Backquote' ? '`' : e.code === 'Backslash' ? '\\' : e.key.toLowerCase();
 const id = SHORT[[(e.ctrlKey || e.metaKey) && 'c', e.altKey && 'a', e.shiftKey && 's', letter].filter(Boolean).join('+')];
 // In a terminal the shell gets its own keys, such as Ctrl+K and Ctrl+L.
 if (id === 'close' && !active) { e.preventDefault(); return; }
 if (!id || (by('wb-terms').contains(document.activeElement) && !['terminal', 'file', 'commands', 'files', 'search', 'git'].includes(id)) || (id === 'file' && by('wb-terms').contains(document.activeElement))) return;
 e.preventDefault(); e.stopPropagation(); run(id);
}, true);

/* ---------- Folders ---------- */
async function loadProjects() { const {grants} = await get('grants'); return [...new Map(grants.filter(g => !g.missing).flatMap(g => [...g.projects, {path: g.path, name: g.path}]).map(p => [p.path.toLowerCase(), p]).reverse()).values()].reverse(); }
const pickFolder = guard(async () => { say('Hộp chọn thư mục đang mở trên máy này…'); const {path} = await call('grant', {}); say(''); if (path) await openRoot(path); });
let events = null;
async function openRoot(path, quiet = false) {
 await start();
 const next = await call('open', {path}); if (root?.id === next.id) return;
 if (!await closeAll([...tabs])) return;
 events?.close(); for (const t of [...terms.values()]) { t.ended = true; dropTerm(t); }
 if (root) backupNow(); for (const doc of docs.values()) doc.model.dispose(); docs.clear(); shut.length = trail.length = 0; step = -1; recent.clear();
 root = {id: next.id, path: next.path, name: next.name, windows: next.windows}; branches.clear(); opened = new Set(load('dirs:' + root.path) ?? []); picked = ''; gitState = null; marks = new Map(); message = load('message:' + root.path) ?? ''; by('wb-hits').replaceChildren(); by('wb-found').textContent = '';
 store('root', root.path); aiNotes = ''; if (!quiet) side('files'); listen(); refreshTree(); refreshGit(); hello(); if (chatReady) post({type: 'ai-office:project', path: root.path});
 for (const t of next.terminals) { const view = attach(t); shownTerm = view; replay(view); } if (next.terminals.length) { by('wb-panel').hidden = false; panelView = 'term'; } drawPanel();
 await restoreUnsaved();
 const last = load('open:' + root.path); for (const p of last?.tabs ?? []) { try { const doc = await docFor(p); if (doc.model) addTab({kind: 'file', path: p}); } catch {} }
 tabs.sort((a, b) => (last?.tabs.indexOf(a.path) ?? 0) - (last?.tabs.indexOf(b.path) ?? 0)); await show(tabs.find(t => t.path === last?.active) ?? tabs[0] ?? null);
}
function listen() {
 const mine = events = new EventSource('/api/ide/events?id=' + root.id); let lost = false;
 mine.onerror = () => { lost = true; if (mine.readyState === 2) setTimeout(() => { if (events === mine) reopen(); }, 3000); };
 mine.onopen = () => { if (lost) { lost = false; for (const t of terms.values()) replay(t); refreshAll(); } };
 mine.onmessage = e => { const data = JSON.parse(e.data); if (data.type === 'term') termEvent(data); else if (data.type === 'exit') { const t = terms.get(data.term); if (t) endTerm(t, data.code, data.message); } else if (data.type === 'fs') changed(data.paths); };
}
// The server restarted: open the same folder again and keep unsaved text.
const reopen = guard(async () => { try { const next = await call('open', {path: root.path}); root.id = next.id; for (const t of [...terms.values()]) { t.ended = true; dropTerm(t); } listen(); refreshAll(); say('Đã kết nối lại.'); } catch { say('Mất kết nối. Hãy mở lại AI Office.', true); const mine = events; setTimeout(() => { if (events === mine) reopen(); }, 4000); } });
let gitTimer = 0; const gitSoon = () => { clearTimeout(gitTimer); gitTimer = setTimeout(refreshGit, 300); };
function changed(paths) {
 gitSoon(); const files = paths.filter(p => !p.startsWith('.git/')); if (!files.length) return;
 if (files.some(p => branches.has(dir(p)))) refreshTree();
 for (const doc of docs.values()) if (files.includes(doc.path)) reload(doc);
}
function refreshAll() { if (!root) return; refreshTree(); refreshGit(); for (const doc of docs.values()) reload(doc); }
addEventListener('focus', () => { if (!pane.hidden) refreshAll(); });
// File events can be missed, on network drives for one, so the file on screen is also checked now and then.
let stamp = '';
setInterval(async () => {
 const doc = active && docs.get(active.path); if (!root || !doc || doc.untitled || pane.hidden || document.hidden) return;
 try { const now = doc.path + (await get('stamp', {path: doc.path})).stamp; if (stamp !== now && docs.get(doc.path) === doc) { if (stamp.startsWith(doc.path)) gitSoon(); stamp = now; reload(doc); } } catch {}
}, 2500);
async function hello() {
 const box = el('div', {}, el('h2', {textContent: root ? root.name : 'Mở một dự án'}), el('p', {textContent: root ? root.path : 'Chọn thư mục trên máy để sửa code, chạy terminal, dùng Git và nhờ AI. AI Office chỉ mở được thư mục bạn đã cấp quyền.'}));
 const drafts = oldDrafts(); by('wb-hello').replaceChildren(box);
 if (root) box.append(el('div', {className: 'wb-keys'}, ...['file', 'commands', 'search', 'terminal', 'ai-edit', 'ai-chat', 'open'].flatMap(id => [el('kbd', {textContent: key(COMMANDS[id][2])}), el('span', {textContent: COMMANDS[id][0]})])));
 else { const list = el('ul', {}, el('li', {}, el('button', {type: 'button', disabled: true, textContent: 'Đang đọc các dự án…'})));
  box.append(el('div', {}, el('button', {type: 'button', className: 'go', textContent: 'Chọn thư mục trên máy', onclick: pickFolder})), list);
  loadProjects().then(all => { list.replaceChildren(...all.map(p => el('li', {}, el('button', {type: 'button', onclick: () => guard(openRoot)(p.path)}, p.name, p.name !== p.path && el('small', {textContent: p.path}))))); list.hidden = !all.length; }, e => { list.replaceWith(el('p', {textContent: e.message}), el('div', {}, el('button', {type: 'button', className: 'line', textContent: 'Thử lại', onclick: hello}))); }); }
 if (drafts.length) box.append(el('p', {textContent: 'Tệp nháp bạn đã lưu trong trình duyệt ở bản cũ:'}), el('ul', {}, ...drafts.map(d => el('li', {}, el('button', {type: 'button', textContent: d.name, onclick: () => guard(newFile)(d.text, d.name)})))));
}
// Files kept in the browser by the earlier editor. They stay there; opening one makes an unsaved copy.
const oldDrafts = () => { try { const all = JSON.parse(localStorage.getItem('ai-office-ide-files-v1')); return Array.isArray(all) ? all.filter(f => typeof f?.name === 'string' && typeof f.text === 'string') : []; } catch { return []; } };

/* ---------- Layout ---------- */
function side(view) {
 wb.classList.toggle('no-side', !view); if (view) { prefs.view = view; keep(); for (const v of ['files', 'search', 'git']) by('wb-' + v).hidden = v !== view; if (view === 'git') refreshGit(); }
 for (const b of wb.querySelectorAll('[data-view]')) b.setAttribute('aria-pressed', b.dataset.view === view); drawGit();
}
for (const b of wb.querySelectorAll('[data-view]')) b.onclick = () => { side(b.getAttribute('aria-pressed') === 'true' ? false : b.dataset.view); if (b.dataset.view === 'search') by('wb-query').focus(); };
navigator.windowControlsOverlay?.addEventListener('geometrychange', () => { if (chatReady) post({type: 'ai-office:theme', dark: prefs.dark, keys: SHORT, inset: window.windowInset?.() || 0}); });
by('wb-tabs').addEventListener('wheel', e => { if (!e.deltaX) { by('wb-tabs').scrollLeft += e.deltaY; e.preventDefault(); } }, {passive: false});
by('wb-term').onclick = () => run('terminal'); by('wb-theme').onclick = () => run('theme'); by('wb-chat').onclick = () => openChat(by('wb-ai').hidden);
by('wb-ai').querySelector('.wb-head').append(icon('close', 'Đóng chat', () => openChat(false)));
by('st-branch').onclick = () => run('branch'); by('st-place').onclick = () => run('line'); by('st-lang').onclick = () => run('language');
by('st-problems').onclick = () => { panelView = 'problems'; by('wb-panel').hidden = false; drawPanel(); };
by('st-eol').onclick = () => { const m = code.getModel(); m.pushEOL(m.getEOL() === '\n' ? 1 : 0); drawTabs(); place(); };
for (const [grip, name, min, max, from] of [[by('wb-side').querySelector('.x'), 'side', 170, 600, e => e.clientX - by('wb-side').getBoundingClientRect().left], [by('wb-ai').querySelector('.x'), 'ai', 300, 900, e => wb.getBoundingClientRect().right - e.clientX], [by('wb-panel').querySelector('.y'), 'panel', 90, 900, e => by('wb-panel').getBoundingClientRect().bottom - e.clientY]]) {
 grip.onpointerdown = e => { e.preventDefault(); grip.setPointerCapture(e.pointerId); grip.classList.add('on'); if (frame) frame.style.pointerEvents = 'none'; };
 grip.onpointermove = e => { if (grip.classList.contains('on')) { prefs[name] = Math.round(Math.max(min, Math.min(max, from(e)))); wb.style.setProperty('--' + name, prefs[name] + 'px'); } };
 grip.onpointerup = grip.onpointercancel = () => { grip.classList.remove('on'); if (frame) frame.style.pointerEvents = ''; keep(); };
}
addEventListener('unhandledrejection', e => { if (e.reason?.name === 'Canceled') e.preventDefault(); }); // Monaco drops work for a closed file this way
addEventListener('beforeunload', e => { if (root) store('dirs:' + root.path, [...opened].slice(0, 200)); if ([...docs.values()].some(isDirty)) { e.preventDefault(); e.returnValue = ''; } });

applyPrefs(); drawTree(); side(innerWidth > 860 ? prefs.view : false);
let visited = false;
document.addEventListener('office-pane', guard(async ({detail}) => {
 if (detail !== 'editor' || visited) return; visited = true; hello(); await start(); if (prefs.aiOpen && innerWidth > 860) openChat();
 const last = load('root'); if (last) try { await openRoot(last, true); } catch (e) { say(e.message, true); }
}));
window.officeWorkbench = {projects: loadProjects, pick: () => { window.officeShell.show('editor'); return pickFolder(); }, open: path => { window.officeShell.show('editor'); return guard(openRoot)(path); }};
})();
