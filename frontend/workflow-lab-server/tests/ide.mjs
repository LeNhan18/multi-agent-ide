import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, realpathSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { rm } from 'node:fs/promises';
import path from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { createIde, vendorFile } from '../ide.mjs';

const origin = 'http://127.0.0.1:8080';
const base = realpathSync(mkdtempSync(path.join(tmpdir(), 'ide-')));
const root = path.join(base, 'dự án'), outside = path.join(base, 'khác'), trash = path.join(base, 'trash');
mkdirSync(path.join(root, 'src'), { recursive: true });
mkdirSync(outside);
writeFileSync(path.join(root, 'src/a.js'), 'const mot = 1;\r\nconst hai = mot;\r\n');
writeFileSync(path.join(root, 'ghi chú.md'), '\uFEFFxin chào Mot\n');
writeFileSync(path.join(root, 'anh.bin'), Buffer.from([0, 1, 2, 255]));
writeFileSync(path.join(outside, 'mat.txt'), 'mot bi mat');
let grants = [{ path: root, projects: [] }];
const ide = createIde(origin, { trash, fetcher: async () => Response.json(grants) });
const send = async (request, wanted = 200) => {
  const response = await ide.route(request, new URL(request.url)), data = await response.json();
  assert.equal(response.status, wanted, JSON.stringify(data));
  return data;
};
const post = (name, body, wanted, from = origin) => send(new Request(origin + '/api/ide/' + name, { method: 'POST', headers: { Origin: from }, body: JSON.stringify(body) }), wanted);
const { id, name } = await post('open', { path: root });
const get = (what, query = {}, wanted) => send(new Request(origin + '/api/ide/' + what + '?' + new URLSearchParams({ id, ...query })), wanted);
const act = (what, body, wanted) => post(what, { id, ...body }, wanted);

try {
  assert.equal(name, 'dự án');
  // Only granted folders open, and only this origin may write
  await post('open', { path: outside }, 403);
  await post('open', { path: path.join(root, '..') }, 403);
  await post('save', { id, path: 'x', text: '' }, 403, 'https://evil.example');
  await get('tree', { id: 'khac' }, 410);

  // Listing and reading
  assert.deepEqual((await get('tree')).entries.map(e => e.name), ['src', 'anh.bin', 'ghi chú.md']);
  const file = await get('file', { path: 'src/a.js' });
  assert.equal(file.text, 'const mot = 1;\r\nconst hai = mot;\r\n');
  const note = await get('file', { path: 'ghi chú.md' });
  assert.deepEqual([note.bom, note.text], [true, 'xin chào Mot\n']);
  assert.equal((await get('file', { path: 'anh.bin' })).kind, 'binary');

  // Nothing leaves the folder: dots, absolute paths, links
  for (const bad of ['../khác/mat.txt', path.join(outside, 'mat.txt'), 'src/../../khác/mat.txt']) await get('file', { path: bad }, 403);
  if (process.platform !== 'win32') {
    symlinkSync(outside, path.join(root, 'link'));
    symlinkSync(path.join(outside, 'moi.txt'), path.join(root, 'dangling'));
    await get('file', { path: 'link/mat.txt' }, 403);
    await get('tree', { path: 'link' }, 403);
    await act('save', { path: 'link/x.txt', text: 'x' }, 403);
    await act('save', { path: 'dangling', text: 'x' }, 404);
    assert.equal((await get('search', { q: 'bi mat' })).results.length, 0);
    rmSync(path.join(root, 'link')); rmSync(path.join(root, 'dangling'));
  }
  await act('save', { path: '.git/hooks/pre-commit', text: 'x' }, 403);

  // Saving notices a change made elsewhere and keeps the byte order mark
  const saved = await act('save', { path: 'ghi chú.md', text: 'mới', hash: note.hash, bom: true });
  assert.equal(readFileSync(path.join(root, 'ghi chú.md'), 'utf8'), '\uFEFFmới');
  assert.equal((await act('save', { path: 'ghi chú.md', text: 'cũ', hash: note.hash }, 409)).code, 'changed');
  await act('save', { path: 'ghi chú.md', text: 'xin chào Mot\n', hash: saved.hash });

  await act('save', { path: 'moi/sau/x.txt', text: 'x', hash: null });
  await act('save', { path: 'moi/sau/x.txt', text: 'y', hash: null }, 409);
  rmSync(path.join(root, 'moi'), { recursive: true });

  // Create, rename, delete to the trash
  await act('create', { path: 'src/moi/b.py' });
  await act('create', { path: 'src/moi/b.py' }, 409);
  await act('create', { path: 'src/a?.js' }, 400);
  await act('move', { from: 'src/moi', to: 'src/moi/trong' }, 400);
  await act('move', { from: 'src/moi/b.py', to: 'src/a.js' }, 409);
  await act('move', { from: 'src/moi/b.py', to: 'src/moi/c.py' });
  const { trash: place } = await act('remove', { path: 'src/moi' });
  assert.ok(!existsSync(path.join(root, 'src/moi')) && existsSync(path.join(place, 'c.py')));
  await act('remove', { path: '' }, 403);
  const [lost] = (await get('trash')).items;
  assert.equal(lost.path, 'src/moi');
  await act('restore', lost);
  assert.ok(existsSync(path.join(root, 'src/moi/c.py')));
  await act('restore', { from: '../..', path: 'x' }, 404);
  await act('remove', { path: 'src/moi/c.py', text: 'chưa lưu' });
  assert.deepEqual((await get('trash')).items.filter(i => i.path === 'src/moi/c.py').length, 2);
  await act('remove', { path: 'src/moi' });

  // Search
  const hits = await get('search', { q: 'mot' });
  assert.deepEqual(hits.results.map(r => [r.path, r.matches.length]), [['ghi chú.md', 1], ['src/a.js', 2]]);
  assert.deepEqual((await get('search', { q: 'mot', case: '1', include: '*.js' })).results[0].matches[1], { line: 2, column: 13, length: 3, before: 'const hai = ', hit: 'mot', after: ';' });
  assert.equal((await get('search', { q: 'm.t = \\d', regex: '1' })).results.length, 1);
  await get('search', { q: '(', regex: '1' }, 400);
  writeFileSync(path.join(root, 'thay.txt'), 'gia $1 GIA\r\ngia_x');
  assert.deepEqual(await act('replace', { q: 'gia', word: true, replacement: '$& giá', paths: ['thay.txt'] }), { files: 1, count: 2, skipped: 0 });
  assert.equal(readFileSync(path.join(root, 'thay.txt'), 'utf8'), '$& giá $1 $& giá\r\ngia_x');
  await act('replace', { q: '(\\w+)_x', regex: true, replacement: '[$1]', paths: ['thay.txt'] });
  assert.match(readFileSync(path.join(root, 'thay.txt'), 'utf8'), /\[gia\]$/);
  // Replacing changes exactly what the search shows, line by line
  const rows = 'foo; \r\nfoo;\nfoo\n';
  for (const [q, to, wanted] of [['^foo', 'x', 'x; \r\nx;\nx\n'], ['\\s+$', '', 'foo;\r\nfoo;\nfoo\n'], [';$', '', 'foo; \r\nfoo\nfoo\n'], ['x*', '-', rows], ['o*', '-', 'f-; \r\nf-;\nf-\n'], ['(f)', '$10', 'f0oo; \r\nf0oo;\nf0oo\n'], ['(?<a>f)(o+)', '$2$<a>$$$&$9', 'oof$foo$9; \r\noof$foo$9;\noof$foo$9\n']]) {
    writeFileSync(path.join(root, 'dong.txt'), rows);
    const shown = (await get('search', { q, regex: '1', include: 'dong.txt' })).results[0]?.matches.length ?? 0;
    assert.equal((await act('replace', { q, regex: true, replacement: to, paths: ['dong.txt'] })).count, shown);
    assert.equal(readFileSync(path.join(root, 'dong.txt'), 'utf8'), wanted);
  }
  writeFileSync(path.join(root, 'dong.txt'), Buffer.from([0x66, 0x6f, 0x6f, 0xe9]));
  assert.deepEqual(await act('replace', { q: 'foo', replacement: 'x', paths: ['dong.txt'] }), { files: 0, count: 0, skipped: 1 });
  rmSync(path.join(root, 'dong.txt'));
  await act('replace', { q: 'a', replacement: 'b', paths: ['../khác/mat.txt'] }, 403);
  rmSync(path.join(root, 'thay.txt'));
  writeFileSync(path.join(root, 'vi.txt'), 'con đường mòn, đường\nđườngray');
  assert.equal((await get('search', { q: 'đường', word: '1' })).results[0].matches.length, 2);
  rmSync(path.join(root, 'vi.txt'));

  // Git
  assert.deepEqual(await get('git'), { repo: false, git: true });
  await act('git', { action: 'init' });
  execFileSync('git', ['config', 'core.autocrlf', 'false'], { cwd: root });
  execFileSync('git', ['config', 'user.name', 't'], { cwd: root }); execFileSync('git', ['config', 'user.email', 't@t'], { cwd: root });
  await act('git', { action: 'stage', paths: ['src/a.js', 'ghi chú.md'] });
  assert.deepEqual((await act('git', { action: 'unstage', paths: ['ghi chú.md'] })).staged.map(f => f.path), ['src/a.js']);
  await act('git', { action: 'commit', message: ' ' }, 400);
  await act('git', { action: 'commit', message: 'Đầu tiên\n\nchi tiết "x" & $HOME' });
  assert.equal((await get('log')).commits[0].subject, 'Đầu tiên');
  writeFileSync(path.join(root, 'src/a.js'), 'hỏng');
  assert.deepEqual((await get('git')).changed.find(c => c.path === 'src/a.js'), { path: 'src/a.js', state: 'M' });
  assert.match((await get('show', { path: 'src/a.js' })).text, /^const mot/);
  assert.equal((await get('show', { path: 'ghi chú.md' })).text, '');
  const after = await act('git', { action: 'discard', paths: ['src/a.js', 'ghi chú.md'] });
  assert.deepEqual(after.changed.map(c => c.path), ['anh.bin']);
  assert.match(readFileSync(path.join(root, 'src/a.js'), 'utf8'), /^const mot/);
  assert.ok(readdirSync(trash, { recursive: true }).some(f => f.endsWith(path.join('src', 'a.js'))));
  // More paths than one command line holds, and drafts are never listed
  const many = Array.from({ length: 6000 }, (_, n) => 'nhieu/tep-co-ten-kha-dai-' + n + '.txt');
  mkdirSync(path.join(root, 'nhieu')); for (const file of many) writeFileSync(path.join(root, file), '');
  mkdirSync(path.join(root, '.agent-drafts/chat-1'), { recursive: true }); writeFileSync(path.join(root, '.agent-drafts/chat-1/a'), '');
  assert.equal((await act('git', { action: 'stage', paths: many })).staged.length, 6000);
  const state = await act('git', { action: 'unstage', paths: many });
  assert.ok(!state.staged.length && !state.changed.some(c => c.path.startsWith('.agent')));
  rmSync(path.join(root, 'nhieu'), { recursive: true }); rmSync(path.join(root, '.agent-drafts'), { recursive: true });
  await act('git', { action: 'branch', name: 'tinh-nang/x' });
  assert.equal((await get('git')).branch, 'tinh-nang/x');
  await act('git', { action: 'checkout', name: '--orphan' }, 400);
  assert.equal((await get('branches')).branches.length, 2);
  // Merging with a conflict: pick a side, finish; or abort
  const edit = text => { writeFileSync(path.join(root, 'src/a.js'), text); return act('git', { action: 'stage', paths: ['src/a.js'] }).then(() => act('git', { action: 'commit', message: text })); };
  await edit('nhánh\n');
  const first = (await get('branches')).branches.find(b => !b.current).name;
  await act('git', { action: 'checkout', name: first }); await edit('chính\n');
  let merging = await act('git', { action: 'merge', name: 'tinh-nang/x' });
  assert.deepEqual([merging.doing, merging.changed.find(c => c.state === '!').path], ['merge', 'src/a.js']);
  assert.match(merging.message, /^Merge branch/);
  assert.equal((await act('git', { action: 'abort' })).doing, '');
  await act('git', { action: 'merge', name: 'tinh-nang/x' });
  writeFileSync(path.join(root, 'src/a.js'), 'sửa tay');
  merging = await act('git', { action: 'theirs', paths: ['src/a.js'] });
  const [kept] = (await get('trash')).items;
  assert.equal(readFileSync(path.join(trash, kept.from, 'dự án', kept.path), 'utf8'), 'sửa tay');
  assert.equal(readFileSync(path.join(root, 'src/a.js'), 'utf8'), 'nhánh\n');
  assert.equal((await act('git', { action: 'commit', message: merging.message })).doing, '');
  await act('git', { action: 'merge', name: '--abort' }, 400);

  // A remote: track, diverge, pull with a merge; stash, amend, undo, commit details
  const far = path.join(base, 'xa.git'), other = path.join(base, 'may-khac'), run = (cwd, ...args) => execFileSync('git', ['-c', 'user.name=x', '-c', 'user.email=x@x', ...args], { cwd, stdio: 'pipe' }).toString();
  run(base, 'init', '-q', '--bare', far); run(root, 'remote', 'add', 'origin', far);
  const here = (await act('git', { action: 'push' })).branch;
  run(base, 'clone', '-q', '-b', here, far, other); writeFileSync(path.join(other, 'moi.txt'), '1'); run(other, 'add', '.'); run(other, 'commit', '-qm', 'xa'); run(other, 'push', '-q', 'origin', here);
  run(other, 'checkout', '-qb', 'tu-xa'); run(other, 'push', '-q', 'origin', 'tu-xa');
  await edit('gần\n');
  const apart = await act('git', { action: 'fetch' });
  assert.deepEqual([apart.ahead, apart.behind], [1, 1]);
  await act('git', { action: 'pull' }, 409);
  const joined = await act('git', { action: 'pull', mode: 'merge' });
  assert.deepEqual([joined.behind, joined.doing, existsSync(path.join(root, 'moi.txt'))], [0, '', true]);
  assert.ok((await get('branches')).branches.some(b => b.remote && b.name === 'origin/tu-xa'));
  assert.equal((await act('git', { action: 'track', name: 'origin/tu-xa' })).upstream, 'origin/tu-xa');
  await act('git', { action: 'checkout', name: here });
  writeFileSync(path.join(root, 'src/a.js'), 'cất đi');
  assert.equal((await act('git', { action: 'stash' })).stashes, 1);
  assert.notEqual(readFileSync(path.join(root, 'src/a.js'), 'utf8'), 'cất đi');
  assert.equal((await act('git', { action: 'unstash' })).stashes, 0);
  await edit('cất đi');
  await act('git', { action: 'commit', mode: 'amend', message: 'Đổi lời' });
  const [last] = (await get('log')).commits, detail = await get('commit', { commit: last.id });
  assert.deepEqual([last.subject, detail.files], ['Đổi lời', [{ state: 'M', path: 'src/a.js' }]]);
  assert.equal((await get('show', { path: 'src/a.js', ref: last.id + '^' })).text, 'gần\n');
  await get('show', { path: 'src/a.js', ref: '--help' }, 400);
  assert.equal((await act('git', { action: 'undo' })).staged[0].path, 'src/a.js');

  // What an AI gets to read before a commit: the staged part alone, or everything; never the keys
  writeFileSync(path.join(root, '.env.local'), 'KEY=bimat\n'); writeFileSync(path.join(root, 'moi.txt'), 'chữ mới\n'); writeFileSync(path.join(root, 'anh.bin'), Buffer.from([0, 1, 2]));
  let change = await get('changes');
  assert.ok(change.staged && change.diff.includes('src/a.js') && !change.diff.includes('moi.txt'));
  await act('git', { action: 'unstage', paths: ['src/a.js'] });
  change = await get('changes');
  assert.ok(!change.staged && change.diff.includes('+chữ mới') && change.diff.includes('src/a.js') && !change.diff.includes('bimat') && !change.diff.includes('\0'));
  assert.deepEqual(change.hidden, ['.env.local']);
  const secret = ['prod.env', '.aws/credentials', 'terraform.tfvars', 'secrets/db.yaml', 'serviceAccountKey.json', '.git-credentials', 'secrets.py'];
  for (const name of secret) { mkdirSync(path.dirname(path.join(root, name)), { recursive: true }); writeFileSync(path.join(root, name), 'bimat\n'); }
  writeFileSync(path.join(root, 'moi.txt'), 'token = "ghp_' + 'a'.repeat(36) + '"\n');
  change = await get('changes');
  assert.ok(!change.diff.includes('bimat') && !change.diff.includes('ghp_') && change.diff.includes('[đã ẩn]') && secret.every(name => change.hidden.includes(name)));
  for (const name of [...secret, '.aws', 'secrets']) rmSync(path.join(root, name), { recursive: true, force: true });
  writeFileSync(path.join(root, 'dai.txt'), 'x'.repeat(100_000));
  change = await get('changes');
  assert.ok(change.cut && change.diff.length <= 36_000);
  for (const name of ['.env.local', 'moi.txt', 'anh.bin', 'dai.txt']) rmSync(path.join(root, name));
  await act('git', { action: 'stage', paths: ['src/a.js'] });
  await act('copy', { from: 'src', to: 'src-ban-sao' });
  assert.ok(existsSync(path.join(root, 'src-ban-sao/a.js')));
  mkdirSync(path.join(root, 'node_modules')); writeFileSync(path.join(root, '.gitignore'), 'node_modules\n'); writeFileSync(path.join(root, 'node_modules/x.js'), 'mot');
  assert.ok(!(await get('files')).files.some(f => f.startsWith('node_modules')));

  // A real terminal: echoes, runs in the folder, resizes, leaves no secrets, closes
  process.env.MCP_OFFICE_TOKEN = 'bimat';
  const term = await act('terminal', { action: 'open', cols: 90, rows: 20 });
  const screen = async () => { const { chunks } = await act('terminal', { action: 'read', term: term.id }); return chunks.map(c => Buffer.from(c, 'base64').toString()).join(''); };
  const until = async pattern => { for (let n = 0; n < 400; n++) { if (pattern.test(await screen())) return; await sleep(50); } assert.fail('terminal: ' + JSON.stringify(await screen())); };
  if (process.platform !== 'win32') {
    await act('terminal', { action: 'resize', term: term.id, cols: 101, rows: 33 });
    await act('terminal', { action: 'input', term: term.id, data: 'echo "[$(stty size)][$MCP_OFFICE_TOKEN][$(basename "$PWD")]"\n' });
    await until(/\[33 101\]\[\]\[dự án\]/);
    await act('terminal', { action: 'input', term: term.id, data: 'sleep 60\n' });
    await sleep(200);
    await act('terminal', { action: 'input', term: term.id, data: '\u0003' });
    await act('terminal', { action: 'input', term: term.id, data: 'echo xo$((1+1))ng\n' });
    await until(/xo2ng/);
  } else {
    await sleep(3000);
    await act('terminal', { action: 'input', term: term.id, data: '"xo" + (1+1) + "ng [$env:MCP_OFFICE_TOKEN]"\r' });
    await until(/xo2ng \[\]/);
  }
  assert.equal((await post('open', { path: root })).terminals.length, 1);
  await act('terminal', { action: 'close', term: term.id });
  for (let n = 0; n < 100 && (await post('open', { path: root })).terminals.length; n++) await sleep(50);
  assert.equal((await post('open', { path: root })).terminals.length, 0);

  // Python: Jedi and Ruff answer for unsaved text, across files, and stay inside the folder
  mkdirSync(path.join(root, 'goi'));
  writeFileSync(path.join(root, 'goi/tien.py'), 'def tinh_thue(gia, ty_le=0.1):\n    \"\"\"Thuế của một món.\"\"\"\n    return gia * ty_le\n');
  const py = "import os\nfrom goi.tien import tinh_thue\n\nprint(tinh_thue(10))\nkhong_co\n", help = (what, more = {}, wanted) => act('python', { do: what, path: 'chinh.py', text: py, ...more }, wanted);
  const seen = await help('definition', { line: 4, column: 8 });
  if (seen.off) console.log('ide: jedi is not installed, Python help not tested');
  else {
    assert.deepEqual(seen.result.places, [{ path: 'goi/tien.py', line: 1, column: 4, name: 'tinh_thue' }]);
    assert.ok((await help('complete', { text: 'import os\nos.getc', line: 2, column: 7 })).result.some(c => c.name === 'getcwd'));
    assert.match((await help('hover', { line: 4, column: 8 })).result, /Thuế của một món/);
    assert.deepEqual((await help('signature', { line: 4, column: 16 })).result.params, ['gia', 'ty_le=0.1']);
    writeFileSync(path.join(root, 'chinh.py'), py);
    const files = (await help('rename', { line: 4, column: 8, name: 'thue' })).result;
    assert.ok(files['goi/tien.py'].startsWith('def thue(') && files['chinh.py'].includes('print(thue(10))'));
    await help('rename', { line: 1, column: 8, name: 'x' }, 409); await help('rename', { line: 4, column: 8, name: 'a b' }, 400);
    const found = (await help('problems')).result;
    assert.ok(found.some(p => p.code === 'F401' && !p.bad) && found.some(p => p.code === 'F821' && p.bad));
    assert.equal((await help('format', { text: 'x=1' })).result, 'x = 1\n');
    await help('format', { text: 'x=(' }, 409);
    assert.ok((await help('symbols', { text: 'class A:\n    def b(self): pass\n' })).result.some(s => s.kind === 'method' && s.in === 'A'));
    assert.equal((await help('definition', { text: 'import os\nos.getcwd', line: 2, column: 5 })).result.outside, true);
    rmSync(path.join(root, 'chinh.py'));
  }
  await help('complete', { path: '../x.py' }, 403);
  rmSync(path.join(root, 'goi'), { recursive: true });

  // A withdrawn grant closes the folder
  grants = [];
  await send(new Request(origin + '/api/ide/grants'));
  await get('file', { path: 'src/a.js' }, 403);

  // Library files are served, nothing beside them is
  assert.equal((await vendorFile('monaco/vs/loader.js')).status, 200);
  for (const bad of ['../workflow-lab/ide.js', 'monaco/../../x.js', 'README.md', 'monaco/LICENSE']) assert.equal((await vendorFile(bad)).status, 404);
  console.log('ide ok');
} finally {
  ide.close();
  // Not rmSync: Windows frees the watched folder only once this process gets back to its event loop
  await rm(base, { recursive: true, force: true, maxRetries: 20, retryDelay: 250 });
}
