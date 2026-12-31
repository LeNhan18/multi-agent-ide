// Files, search, Git and terminals for the editor page. Only folders the user has granted can be opened;
// the Python backend keeps that list, and it is the same one the shared chat uses.
import { spawn, execFile } from 'node:child_process';
import { createHash, randomUUID } from 'node:crypto';
import { watch } from 'node:fs';
import { cp, lstat, mkdir, open, readdir, readFile, realpath, rename, rm, stat, writeFile } from 'node:fs/promises';
import { homedir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { Worker } from 'node:worker_threads';

const MAX_FILE = 5 * 1024 * 1024;
const MAX_FILES = 20_000;
const MAX_TERMINALS = 8;
const KEEP_OUTPUT = 200_000;
const GRANTS_FOR = 15_000;
const SKIP = new Set(['.git', '.agent-worktrees', '.agent-drafts', 'node_modules', '.venv', 'venv', '__pycache__', '.next', '.mypy_cache', '.pytest_cache', '.ruff_cache']);
const HIDDEN = new Set(['.git', '.agent-worktrees', '.agent-drafts']);
const IMAGES = { png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', gif: 'image/gif', webp: 'image/webp', svg: 'image/svg+xml', bmp: 'image/bmp', ico: 'image/x-icon' };
const PRIVATE = new RegExp([
  /(?:^|\/)\.env(?!\.(?:example|sample|template)$)[^/]*$/, /\.(?:env|pem|key|p12|pfx|jks|keystore|kdbx|ppk|tfvars|tfstate)(?:\.json)?$/,
  /(?:^|\/)(?:\.npmrc|\.pypirc|[._]netrc|\.pgpass|\.git-credentials|\.htpasswd|id_(?:rsa|dsa|ecdsa|ed25519)[^/]*)$/,
  /(?:^|\/)(?:\.aws|\.ssh|\.gnupg|\.docker|\.kube|secrets?|credentials?)\//, /(?:^|\/)credentials?$/,
  /(?:credential|secret|service[-_]?account|adminsdk)[^/]*\.(?:json|ya?ml|toml|ini|txt|cfg|conf|properties|py|js|ts|php|rb)$/].map(r => r.source).join('|'), 'i');
// Keys that sit in ordinary files are blanked out one by one.
const KEYS = /-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)|\b(?:sk-[\w-]{16,}|gh[pousr]_\w{20,}|github_pat_\w{20,}|AKIA[0-9A-Z]{16}|AIza[\w-]{30,}|xox[abeprs]-[\w-]{10,}|glpat-[\w-]{16,})/g;
const MAX_CHANGES = 36_000;
// This app's own secrets, which a shell or Git has no use for.
const OWN_ENV = ['AI_OFFICE_SESSION_TOKEN', 'MCP_BRIDGE_TOKEN', 'MCP_OFFICE_TOKEN', 'NOTION_API_KEY', 'OUTLOOK_ACCESS_TOKEN'];
const here = path.dirname(fileURLToPath(import.meta.url));

class Problem extends Error {
  constructor(message, status = 400, code = '') { super(message); this.status = status; this.code = code; }
}
const reply = (data, status = 200) => Response.json(data, { status, headers: { 'Cache-Control': 'no-store' } });
const hash = data => createHash('sha256').update(data).digest('hex');
const inside = (root, target) => { const rel = path.relative(root, target); return rel === '' || (!rel.startsWith('..' + path.sep) && rel !== '..' && !path.isAbsolute(rel)); };

function childEnv(extra = {}) {
  const env = { ...process.env, ...extra };
  for (const name of Object.keys(env)) if (OWN_ENV.includes(name.toUpperCase())) delete env[name];
  return env;
}

export function createIde(origin, {
  port = Number(process.env.AI_OFFICE_BACKEND_PORT || 8000), fetcher = fetch,
  python = process.env.AI_OFFICE_PYTHON || (process.platform === 'win32' ? 'python' : 'python3'),
  trash = path.join(homedir(), '.ai-office', 'trash'),
} = {}) {
  const roots = new Map(), terminals = new Map(), streams = new Set();
  let grants = [], grantsAt = 0;

  // ---------------------------------------------------------------- folders
  async function backend(method, body) {
    let response;
    try {
      response = await fetcher('http://127.0.0.1:' + port + '/api/chat/folders', {
        method, redirect: 'error', body: body && JSON.stringify(body),
        headers: { 'X-AI-Office': '1', 'Content-Type': 'application/json' },
        signal: AbortSignal.timeout(method === 'POST' ? 610_000 : 15_000),
      });
    } catch { throw new Problem('Backend chưa chạy. Mở lại AI Office rồi thử lại.', 503, 'offline'); }
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Problem(typeof data.detail === 'string' ? data.detail : 'Không đọc được danh sách thư mục.', 409);
    return data;
  }
  async function loadGrants(force = false) {
    if (force || Date.now() - grantsAt > GRANTS_FOR) { grants = await backend('GET'); grantsAt = Date.now(); }
    return grants;
  }
  async function granted(folder, force) {
    for (const grant of await loadGrants(force)) {
      const base = await realpath(grant.path).catch(() => null);
      if (base && inside(base, folder)) return true;
    }
    return false;
  }
  async function openRoot(folder) {
    const root = typeof folder === 'string' && path.isAbsolute(folder) ? await realpath(folder).catch(() => null) : null;
    if (!root || !(await stat(root)).isDirectory()) throw new Problem('Không tìm thấy thư mục này.', 404);
    if (!await granted(root, true)) throw new Problem('Chưa cấp quyền cho thư mục này. Bấm Mở thư mục khác để cấp quyền.', 403);
    let id = [...roots].find(([, r]) => r.root === root)?.[0];
    if (!id) { id = randomUUID(); roots.set(id, { root, watcher: null }); }
    return { id, path: root, name: path.basename(root) || root, windows: process.platform === 'win32',
      terminals: [...terminals.values()].filter(t => t.rootId === id && !t.ended).map(t => ({ id: t.id, title: t.title })) };
  }
  async function rootOf(id) {
    const found = roots.get(id);
    if (!found) throw new Problem('Hãy mở lại thư mục.', 410, 'closed');
    if (!await granted(found.root)) throw new Problem('Quyền với thư mục này đã được gỡ.', 403);
    return found.root;
  }

  // Resolves a relative path and refuses anything that leaves the folder, through links too.
  async function locate(root, relative, { write = false } = {}) {
    if (typeof relative !== 'string' || relative.includes('\0') || relative.length > 2000) throw new Problem('Đường dẫn không hợp lệ.');
    const target = path.resolve(root, relative);
    if (!inside(root, target)) throw new Problem('Đường dẫn nằm ngoài thư mục đang mở.', 403);
    if (write && (target === root || path.relative(root, target).split(path.sep)[0].toLowerCase() === '.git')) throw new Problem('Không sửa được mục này từ đây.', 403);
    let existing = target;
    while (existing !== root) {
      const real = await realpath(existing).catch(() => null);
      if (real) { if (!inside(root, real)) throw new Problem('Đường dẫn nằm ngoài thư mục đang mở.', 403); break; }
      if (await lstat(existing).catch(() => null)) throw new Problem('Liên kết này không trỏ tới tệp nào.', 404);
      existing = path.dirname(existing);
    }
    return target;
  }
  const rel = (root, target) => path.relative(root, target).split(path.sep).join('/');
  function fileName(name) {
    if (/[<>:"|?*\u0000-\u001f]/.test(name.split('/').at(-1)) || /[ .]$/.test(name) || /^(?:con|prn|aux|nul|com\d|lpt\d)(?:\.|$)/i.test(name.split('/').at(-1)) || !name.split('/').at(-1)) throw new Problem('Tên này không hợp lệ.');
    return name;
  }

  async function tree(root, folder) {
    const target = await locate(root, folder);
    const entries = (await readdir(target, { withFileTypes: true })).filter(e => !HIDDEN.has(e.name));
    const rows = await Promise.all(entries.map(async entry => {
      const dir = entry.isDirectory() || (entry.isSymbolicLink() && Boolean((await stat(path.join(target, entry.name)).catch(() => null))?.isDirectory()));
      return { name: entry.name, dir, dim: SKIP.has(entry.name) };
    }));
    const sorter = new Intl.Collator('vi', { numeric: true, sensitivity: 'base' });
    return rows.sort((a, b) => b.dir - a.dir || sorter.compare(a.name, b.name));
  }

  async function read(root, name) {
    const target = await locate(root, name);
    const info = await stat(target).catch(() => null);
    if (!info?.isFile()) throw new Problem('Tệp đã được di chuyển hoặc xóa.', 404, 'missing');
    if (!/\.svg$/i.test(target) && Object.hasOwn(IMAGES, path.extname(target).slice(1).toLowerCase())) return { kind: 'image', size: info.size };
    if (info.size > MAX_FILE) return { kind: 'large', size: info.size };
    const data = await readFile(target);
    let text;
    try { text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(data); } catch { return { kind: 'binary', size: info.size }; }
    if (text.includes('\0')) return { kind: 'binary', size: info.size };
    const bom = text.startsWith('\uFEFF');
    return { kind: 'text', text: bom ? text.slice(1) : text, bom, hash: hash(data), size: info.size };
  }

  // Written beside the target first, so a crash never leaves half a file.
  async function save(root, { path: name, text, hash: expected, bom }) {
    if (typeof text !== 'string') throw new Problem('Thiếu nội dung tệp.');
    const target = await locate(root, name, { write: true });
    const data = Buffer.from((bom ? '\uFEFF' : '') + text);
    if (data.length > MAX_FILE) throw new Problem('Tệp lớn hơn 5 MB.');
    const current = await readFile(target).catch(error => { if (error.code === 'ENOENT') return null; throw error; });
    if (expected !== undefined && (current ? hash(current) : null) !== expected) throw new Problem('Tệp trên máy đã thay đổi sau khi bạn mở.', 409, 'changed');
    const real = current ? await realpath(target) : target;
    if (!current) await mkdir(path.dirname(target), { recursive: true });
    const mode = current ? (await stat(real)).mode : undefined;
    const temporary = path.join(path.dirname(real), '.' + path.basename(real) + '.' + randomUUID().slice(0, 8) + '.tmp');
    try {
      await writeFile(temporary, data, { mode });
      // On Windows a virus scan or an indexer may hold the file for a moment.
      for (let n = 0; ; n++) try { await rename(temporary, real); break; } catch (error) { if (n > 4 || !['EPERM', 'EACCES', 'EBUSY'].includes(error.code)) throw error; await new Promise(r => setTimeout(r, 60 * 2 ** n)); }
    }
    catch (error) { await rm(temporary, { force: true }); throw error; }
    return { hash: hash(data) };
  }

  async function copyEntry(root, { from, to }) {
    const source = await locate(root, from, { write: true }), target = await locate(root, fileName(to), { write: true });
    if (inside(source, target)) throw new Problem('Không chép thư mục vào chính nó.');
    if (await lstat(target).catch(() => null)) throw new Problem('Đã có mục trùng tên.', 409);
    await cp(source, target, { recursive: true, verbatimSymlinks: true });
    return {};
  }
  async function create(root, { path: name, dir }) {
    const target = await locate(root, fileName(name), { write: true });
    if (await lstat(target).catch(() => null)) throw new Problem('Đã có mục trùng tên.', 409);
    await mkdir(dir ? target : path.dirname(target), { recursive: true });
    if (!dir) await writeFile(target, '', { flag: 'wx' });
    return {};
  }
  async function move(root, { from, to }) {
    const source = await locate(root, from, { write: true }), target = await locate(root, fileName(to), { write: true });
    if (source !== target && inside(source, target)) throw new Problem('Không chuyển thư mục vào chính nó.');
    // Changing only upper and lower case finds the same file on Windows and macOS.
    if (source.toLowerCase() !== target.toLowerCase() && await lstat(target).catch(() => null)) throw new Problem('Đã có mục trùng tên.', 409);
    await mkdir(path.dirname(target), { recursive: true });
    await rename(source, target);
    return {};
  }
  // Deleted and discarded files go to AI Office's own trash folder, so a slip can be undone by hand.
  async function toTrash(root, target, keep = false) {
    const folder = path.join(trash, new Date().toISOString().replace(/[:.]/g, '-') + '-' + randomUUID().slice(0, 4));
    const place = path.join(folder, path.basename(root), path.relative(root, target));
    await mkdir(path.dirname(place), { recursive: true });
    await writeFile(path.join(folder, 'origin.json'), JSON.stringify({ root, at: Date.now() / 1000, paths: [rel(root, target)] }));
    if (keep) await cp(target, place, { recursive: true, verbatimSymlinks: true });
    else await rename(target, place).catch(async error => {
      if (error.code !== 'EXDEV') throw error; // the trash is on another drive
      await cp(target, place, { recursive: true, verbatimSymlinks: true });
      await rm(target, { recursive: true });
    });
    return place;
  }
  async function deleted(root) {
    const items = [];
    for (const name of (await readdir(trash).catch(() => [])).sort().reverse()) {
      const origin = await readFile(path.join(trash, name, 'origin.json'), 'utf8').then(JSON.parse).catch(() => null);
      if (origin?.root !== root || !Array.isArray(origin.paths)) continue;
      for (const file of origin.paths) if (typeof file === 'string' && await lstat(path.join(trash, name, path.basename(root), file)).catch(() => null)) items.push({ from: name, path: file, at: origin.at });
      if (items.length >= 300) break;
    }
    return items;
  }
  // What stands in the place now goes to the trash itself, so restoring can be undone too.
  async function restore(root, { from, path: name }) {
    if (!(await deleted(root)).some(i => i.from === from && i.path === name)) throw new Problem('Mục này không còn trong thùng rác.', 404);
    const target = await locate(root, name, { write: true });
    if (await lstat(target).catch(() => null)) await toTrash(root, target);
    await mkdir(path.dirname(target), { recursive: true });
    await cp(path.join(trash, from, path.basename(root), name), target, { recursive: true, verbatimSymlinks: true });
    return {};
  }
  // `text` is an open file's unsaved text, kept beside the saved version.
  async function remove(root, { path: name, text }) {
    const target = await locate(root, name, { write: true });
    if (!await lstat(target).catch(() => null)) throw new Problem('Mục này không còn nữa.', 404);
    if (typeof text === 'string') { await toTrash(root, target, true); await writeFile(target, text); }
    return { trash: await toTrash(root, target) };
  }

  // -------------------------------------------------------------------- git
  function git(root, args, { input, ok = [0], timeout = 30_000, literal = '1', partial = false } = {}) {
    return new Promise((resolve, reject) => {
      const child = execFile('git', ['-c', 'core.quotepath=off', '-c', 'core.longpaths=true', '-c', 'core.fsmonitor=false', ...args], {
        cwd: root, timeout, maxBuffer: 32 * 1024 * 1024, encoding: 'buffer', windowsHide: true,
        env: childEnv({ GIT_TERMINAL_PROMPT: '0', GIT_LITERAL_PATHSPECS: literal, GIT_OPTIONAL_LOCKS: '0' }),
      }, (error, out, err) => {
        const code = error ? error.code : 0;
        if (code === 'ENOENT') return reject(new Problem('Chưa cài Git trên máy.', 409, 'nogit'));
        if (partial && code === 'ERR_CHILD_PROCESS_STDIO_MAXBUFFER') return resolve(out);
        if (!ok.includes(code)) return reject(new Problem((err.toString().trim() || out.toString().trim() || 'Git không chạy được.').slice(-1500), 409, 'git'));
        resolve(out);
      });
      child.stdin.on('error', () => {});
      child.stdin.end(input);
    });
  }
  async function status(root) {
    let out;
    try { out = (await git(root, ['status', '--porcelain=v2', '--branch', '-z', '--untracked-files=all', '--find-renames', '--', '.'])).toString(); }
    catch (error) { if (error.code === 'nogit' || /not a git repository/i.test(error.message)) return { repo: false, git: error.code !== 'nogit' }; throw error; }
    const prefix = (await git(root, ['rev-parse', '--show-prefix'])).toString().trim();
    const local = name => prefix && name.startsWith(prefix) ? name.slice(prefix.length) : name;
    const state = { repo: true, branch: '', upstream: '', ahead: 0, behind: 0, staged: [], changed: [], stashes: 0, doing: '', message: '' };
    const parts = out.split('\0'), own = name => name.split('/').some(part => HIDDEN.has(part)); // drafts are not the user's files
    for (let n = 0; n < parts.length; n++) {
      const line = parts[n];
      if (line.startsWith('# branch.head ')) state.branch = line.slice(14);
      else if (line.startsWith('# branch.upstream ')) state.upstream = line.slice(18);
      else if (line.startsWith('# branch.ab ')) [state.ahead, state.behind] = line.slice(12).split(' ').map(v => Math.abs(Number(v)));
      else if (line.startsWith('? ') && own(line.slice(2))) continue;
      else if (line.startsWith('? ')) state.changed.push({ path: local(line.slice(2)), state: 'U' });
      else if (line.startsWith('u ')) state.changed.push({ path: local(line.split(' ').slice(10).join(' ')), state: '!' });
      else if (/^[12] /.test(line)) {
        const fields = line.split(' '), name = local(fields.slice(line[0] === '1' ? 8 : 9).join(' ')), from = line[0] === '2' ? local(parts[++n]) : undefined;
        if (fields[1][0] !== '.') state.staged.push({ path: name, from, state: fields[1][0] });
        if (fields[1][1] !== '.') state.changed.push({ path: name, state: fields[1][1] });
      }
    }
    state.stashes = (await git(root, ['stash', 'list', '--format=%H'], { ok: [0, 128] })).toString().split('\n').filter(Boolean).length;
    for (const [doing, file] of [['merge', 'MERGE_HEAD'], ['cherry-pick', 'CHERRY_PICK_HEAD'], ['revert', 'REVERT_HEAD'], ['rebase', 'rebase-merge'], ['rebase', 'rebase-apply']]) {
      const where = path.resolve(root, (await git(root, ['rev-parse', '--git-path', file])).toString().trim());
      if (!await stat(where).catch(() => null)) continue;
      state.doing = doing;
      if (doing === 'merge') state.message = (await readFile(path.join(path.dirname(where), 'MERGE_MSG'), 'utf8').catch(() => '')).replace(/^#.*\n?/gm, '').trim();
      break;
    }
    return state;
  }
  async function show(root, name, ref) {
    await locate(root, name);
    if (ref && !/^(?:index|HEAD|[0-9a-f]{40}\^?)$/.test(ref)) throw new Problem('Phiên bản không hợp lệ.');
    const spec = (ref === 'index' ? ':' : (ref || 'HEAD') + ':') + './' + name;
    const data = await git(root, ['show', spec], { ok: [0, 128] });
    return { text: data.subarray(0, 8192).includes(0) || data.length > MAX_FILE ? null : data.toString('utf8').replace(/^\uFEFF/, '') };
  }
  // What a commit would hold, as text for an AI: staged changes, or everything when nothing is staged.
  // Files that usually hold keys are named, never read out.
  async function changesText(root) {
    const state = await status(root);
    if (!state.repo) throw new Problem('Thư mục này chưa dùng Git.', 409);
    const staged = state.staged.length > 0, all = staged ? state.staged : state.changed.filter(c => c.state !== '!'), hidden = all.filter(c => PRIVATE.test(c.path) || PRIVATE.test(c.from ?? ''));
    const open = all.filter(c => !hidden.includes(c)), tracked = open.filter(c => c.state !== 'U').flatMap(c => c.from ? [c.path, c.from] : [c.path]);
    const born = (await git(root, ['rev-parse', '--verify', '-q', 'HEAD'], { ok: [0, 1] })).length > 0;
    let diff = '', cut = false;
    const add = raw => { let text = raw.replace(KEYS, '[đã ẩn]'); if (diff.length + text.length > MAX_CHANGES) { cut = true; text = text.slice(0, Math.max(0, MAX_CHANGES - diff.length)); } diff += text; };
    for (let n = 0; n < tracked.length && !cut; n += 100) add((await git(root, ['diff', '--no-color', '--no-ext-diff', '--no-textconv', '--submodule=short', '--find-renames', ...(staged ? ['--cached'] : born ? ['HEAD'] : []), '--relative', '--', ...tracked.slice(n, n + 100)], { partial: true })).toString());
    for (const c of open.filter(c => c.state === 'U')) {
      if (cut) break;
      const target = await locate(root, c.path), info = await lstat(target).catch(() => null);
      if (!info?.isFile()) continue;
      const data = info.size > 200_000 ? null : await readFile(target);
      add(`+++ b/${c.path} (tệp mới)\n` + (!data || data.subarray(0, 8192).includes(0) ? '(tệp lớn hoặc không phải chữ)\n' : data.toString('utf8').replace(/^/gm, '+') + '\n'));
    }
    return { diff, cut, staged, files: open.length, hidden: hidden.map(c => c.path), subjects: born ? (await log(root)).map(c => c.subject).filter(s => !/^(?:Merge |AI Office: )/.test(s)).slice(0, 8) : [] };
  }
  async function branches(root) {
    const rows = (await git(root, ['for-each-ref', '--sort=-committerdate', '--count=400', '--format=%(refname)%09%(HEAD)', 'refs/heads', 'refs/remotes'])).toString();
    const all = rows.split('\n').filter(row => row && !/^refs\/remotes\/[^/]+\/HEAD\t/.test(row)).map(row => {
      const [ref, head] = row.split('\t'), remote = ref.startsWith('refs/remotes/');
      return { name: ref.slice(remote ? 13 : 11), current: head === '*', remote };
    });
    const local = new Set(all.filter(b => !b.remote).map(b => b.name));
    return all.filter(b => !b.remote || !local.has(b.name.split('/').slice(1).join('/')));
  }
  async function log(root, name) {
    const rows = await git(root, ['log', '-n', '100', '--format=%H%x1f%h%x1f%an%x1f%at%x1f%s%x1e', ...(name ? ['--', name] : [])], { ok: [0, 128] });
    return rows.toString().split('\x1e').map(r => r.trim()).filter(Boolean).map(row => {
      const [id, short, author, at, subject] = row.split('\x1f');
      return { id, short, author, at: Number(at), subject };
    });
  }
  async function commitFiles(root, id) {
    if (!/^[0-9a-f]{40}$/.test(id ?? '')) throw new Problem('Commit không hợp lệ.');
    const parts = (await git(root, ['diff-tree', '-r', '-z', '--root', '--no-commit-id', '--name-status', '--no-renames', '-m', '--first-parent', '--relative', id])).toString().split('\0');
    const files = [];
    for (let n = 0; n + 1 < parts.length; n += 2) files.push({ state: parts[n][0], path: parts[n + 1] });
    return { files: files.slice(0, 2000), message: (await git(root, ['show', '-s', '--format=%B', id])).toString().trim() };
  }
  async function gitAction(root, { action, paths = [], message = '', name = '', mode = '' }) {
    if (!Array.isArray(paths) || paths.length > 200_000) throw new Problem('Danh sách tệp không hợp lệ.');
    for (const p of paths) await locate(root, p);
    // Paths go through stdin: Windows limits a command line to about 32,000 characters.
    const listed = (args, names, extra) => git(root, [...args, '--pathspec-from-file=-', '--pathspec-file-nul'], { input: names.join('\0'), timeout: 180_000, ...extra });
    const born = async () => (await git(root, ['rev-parse', '--verify', '-q', 'HEAD'], { ok: [0, 1] })).length > 0;
    const remote = { timeout: 180_000 };
    if (['stage', 'unstage', 'discard'].includes(action) && !paths.length) throw new Problem('Chưa chọn tệp nào.');
    if (action === 'init') await git(root, ['init']);
    else if (action === 'stage') await listed(['add', '-A'], paths);
    else if (action === 'unstage') await listed(await born() ? ['reset', '-q'] : ['rm', '-r', '-q', '--cached'], paths);
    else if (action === 'discard') {
      const changed = new Map((await status(root)).changed.map(c => [c.path, c.state])), tracked = [];
      for (const p of paths) {
        const target = await locate(root, p, { write: true }), exists = await lstat(target).catch(() => null);
        if (!changed.has(p)) continue;
        if (exists) await toTrash(root, target, changed.get(p) !== 'U');
        if (changed.get(p) !== 'U') tracked.push(p);
      }
      if (tracked.length) await listed(['checkout', '-q'], tracked);
    } else if (action === 'ours' || action === 'theirs') {
      const clash = new Set((await status(root)).changed.filter(c => c.state === '!').map(c => c.path));
      for (const p of paths.filter(p => clash.has(p))) {
        const target = await locate(root, p, { write: true });
        if (await lstat(target).catch(() => null)) await toTrash(root, target, true); // it may hold work done by hand
        // A side that deleted the file has no version to check out.
        const taken = await git(root, ['checkout', '--' + action, '--', p]).then(() => true, () => false);
        await git(root, taken ? ['add', '--', p] : ['rm', '-q', '--force', '--', p]);
      }
    } else if (action === 'abort' || action === 'continue') {
      const { doing } = await status(root);
      if (!doing) throw new Problem('Không có việc gộp nào đang dở.');
      await git(root, ['-c', 'core.editor=true', doing, '--' + action], { timeout: 180_000 });
    } else if (action === 'merge') {
      if (typeof name !== 'string' || !(await branches(root)).some(b => b.name === name)) throw new Problem('Không có nhánh này.');
      await git(root, ['merge', '--no-edit', name], { ok: [0, 1], timeout: 180_000 });
      const after = await status(root);
      if (!after.doing && !(await git(root, ['for-each-ref', '--merged=HEAD', '--format=%(refname:short)', 'refs/heads', 'refs/remotes'])).toString().split('\n').includes(name)) throw new Problem('Chưa gộp được vì có tệp đang sửa dở. Hãy commit trước rồi thử lại.', 409);
      return after;
    } else if (action === 'commit') {
      if (typeof message !== 'string' || !message.trim() || message.length > 20_000) throw new Problem('Hãy viết nội dung commit.');
      await git(root, ['commit', '-q', ...(mode === 'amend' ? ['--amend'] : []), '-F', '-'], { input: message, timeout: 180_000 }); // hooks may take a while
    } else if (action === 'checkout' || action === 'branch') {
      if (typeof name !== 'string' || name.startsWith('-') || name.length > 200) throw new Problem('Tên nhánh không hợp lệ.');
      await git(root, ['check-ref-format', '--branch', name]).catch(() => { throw new Problem('Tên nhánh không hợp lệ.'); });
      await git(root, action === 'branch' ? ['checkout', '-q', '-b', name] : ['checkout', '-q', name, '--'], { timeout: 180_000 });
    } else if (action === 'fetch') await git(root, ['fetch', '--prune'], remote);
    else if (action === 'pull') {
      const how = { merge: ['--no-rebase', '--no-edit'], rebase: ['--rebase'] }[mode] ?? ['--ff-only'];
      try { await git(root, ['pull', ...how], remote); } catch (error) { if (!(await status(root)).doing) throw error; } // stopped at a conflict
    } else if (action === 'track') {
      if (!(await branches(root)).some(b => b.remote && b.name === name)) throw new Problem('Không có nhánh này.');
      await git(root, ['checkout', '-q', '--track', name], { timeout: 180_000 });
    } else if (action === 'stash') await git(root, ['stash', 'push', '--include-untracked', '-m', message.slice(0, 200) || 'AI Office'], { literal: '0', timeout: 180_000 }); // stash uses patterns itself
    else if (action === 'unstash') {
      try { await git(root, ['stash', 'pop'], { literal: '0', timeout: 180_000 }); }
      catch (error) { if (!(await status(root)).changed.some(c => c.state === '!')) throw error; } // a conflict is shown in the list
    }
    else if (action === 'undo') {
      if (!(await git(root, ['rev-parse', '--verify', '-q', 'HEAD^'], { ok: [0, 1] })).length) throw new Problem('Đây là commit đầu tiên nên không hoàn tác được.');
      await git(root, ['reset', '-q', '--soft', 'HEAD^']);
    }
    else if (action === 'push') {
      const { branch, upstream } = await status(root);
      await git(root, upstream ? ['push'] : ['push', '-u', 'origin', branch], remote);
    } else throw new Problem('Không có thao tác này.');
    return status(root);
  }

  async function list(root) {
    try {
      const out = (await git(root, ['ls-files', '-z', '--cached', '--others', '--exclude-standard', '--deduplicate', '--', '.'])).toString();
      return out.split('\0').filter(f => f && !f.split('/').some(part => HIDDEN.has(part))).slice(0, MAX_FILES);
    } catch { /* not a repository: walk it */ }
    const files = [], folders = [root];
    while (folders.length && files.length < MAX_FILES) {
      const folder = folders.shift();
      for (const entry of await readdir(folder, { withFileTypes: true }).catch(() => [])) {
        if (entry.isDirectory() && !SKIP.has(entry.name)) folders.push(path.join(folder, entry.name));
        else if (entry.isFile() && files.length < MAX_FILES) files.push(rel(root, path.join(folder, entry.name)));
      }
    }
    return files;
  }
  const globs = value => value.split(',').map(g => g.trim()).filter(Boolean).map(g => {
    const source = g.replace(/[.+^${}()|[\]\\]/g, '\\$&').replace(/\*\*\/?|\*|\?/g, m => m === '?' ? '[^/]' : m === '*' ? '[^/]*' : '.*');
    return new RegExp(g.includes('/') ? '^' + source + '(?:/|$)' : '(?:^|/)' + source + '(?:/|$)', 'i');
  });
  async function look(root, { q: query, regex, case: matchCase, word, include, exclude, paths, replacement }, signal) {
    if (typeof query !== 'string' || !query || query.length > 1000) throw new Problem('Nhập nội dung cần tìm.');
    if (regex) try { new RegExp(query, 'u'); } catch { throw new Problem('Biểu thức tìm kiếm không hợp lệ.'); }
    const only = globs(include ?? ''), never = globs(exclude ?? ''), all = paths ?? await list(root);
    // Links could point outside the folder, so they are not followed here.
    const files = [];
    for (const file of all) if ((!only.length || only.some(g => g.test(file))) && !never.some(g => g.test(file)) && !(await lstat(path.join(root, file)).catch(() => null))?.isSymbolicLink()) files.push(file);
    return new Promise((resolve, reject) => {
      const results = [];
      const worker = new Worker(new URL('./ide-search.mjs', import.meta.url), { workerData: {
        root, files, query, regex, matchCase, word, replacement, maxBytes: MAX_FILE, maxMatches: 2000 } });
      const finish = value => { clearTimeout(timer); worker.terminate(); value instanceof Error ? reject(value) : resolve(value); };
      const done = (cut, large = 0) => finish({ results: results.sort((a, b) => a.path.localeCompare(b.path)), cut, large });
      const timer = setTimeout(() => replacement === undefined ? done(true) : finish(new Problem('Biểu thức này chạy quá lâu. Chưa thay gì.')), 20_000);
      signal?.addEventListener('abort', () => done(true), { once: true });
      worker.on('message', m => { if (m.done) done(m.cut, m.large); else results.push(m); });
      worker.on('error', finish);
    });
  }
  const search = (root, params, signal) => look(root, { q: params.get('q'), include: params.get('include') ?? '', exclude: params.get('exclude') ?? '', ...Object.fromEntries(['regex', 'case', 'word'].map(k => [k, params.get(k) === '1'])) }, signal);
  // The version before the change goes to the trash folder, as with every other overwritten file.
  async function replace(root, body) {
    if (typeof body.replacement !== 'string' || body.replacement.length > 10_000 || !Array.isArray(body.paths)) throw new Problem('Yêu cầu không hợp lệ.');
    for (const p of body.paths) await locate(root, p, { write: true });
    const { results } = await look(root, { ...body, include: '' });
    let count = 0, files = 0;
    for (const r of results) {
      const target = await locate(root, r.path, { write: true }), current = await readFile(target);
      if (current.toString('utf8') !== r.before || !Buffer.from(r.before).equals(current)) continue; // changed meanwhile, or not UTF-8
      await toTrash(root, target, true);
      await save(root, { path: r.path, text: r.after });
      count += r.count; files++;
    }
    return { files, count, skipped: results.length - files };
  }

  // ------------------------------------------------------- events, terminals
  function emit(rootId, data) {
    const line = 'data: ' + JSON.stringify(data) + '\n\n';
    for (const s of streams) if (s.rootId === rootId) s.out.write(line);
  }
  function follow(rootId) {
    const entry = roots.get(rootId);
    if (entry.watcher) return;
    let changed = new Set(), timer = 0;
    const flush = () => { timer = 0; emit(rootId, { type: 'fs', paths: [...changed].slice(0, 300) }); changed = new Set(); };
    try {
      entry.watcher = watch(entry.root, { recursive: true }, (_, name) => {
        const file = String(name ?? '').split(path.sep).join('/'), top = file.split('/');
        // Inside .git only these say that the branch or the index moved.
        if (top[0] === '.git' ? !/^\.git\/(HEAD|index|refs\/.*|MERGE_HEAD)$/.test(file) : top.some(p => SKIP.has(p)) || /\.[0-9a-f]{8}\.tmp$/.test(file)) return;
        changed.add(file);
        timer ||= setTimeout(flush, 250);
      });
      entry.watcher.on('error', () => { entry.watcher?.close(); entry.watcher = null; });
    } catch { entry.watcher = null; } // the page still refreshes when it regains focus
  }
  function openTerminal(rootId, root, { cols, rows }) {
    if ([...terminals.values()].filter(t => !t.ended).length >= MAX_TERMINALS) throw new Problem('Đã mở ' + MAX_TERMINALS + ' terminal. Hãy đóng bớt.', 409);
    const size = [cols, rows].map((v, i) => Number.isInteger(v) && v > 1 && v < 1000 ? v : [80, 24][i]);
    const child = spawn(python, ['-u', path.join(here, 'terminal_host.py'), root, ...size.map(String)], {
      cwd: here, windowsHide: true, env: childEnv({ PYTHONUTF8: '1', AI_OFFICE_TERMINAL: '1' }), stdio: ['pipe', 'pipe', 'pipe'] });
    const used = new Set([...terminals.values()].filter(t => t.rootId === rootId && !t.ended).map(t => t.number));
    let number = 1; while (used.has(number)) number++;
    const terminal = { id: randomUUID(), rootId, number, title: 'Terminal ' + number, child, kept: [], size: 0, seq: 0, ended: false };
    let rest = '', errors = '';
    const end = code => {
      if (terminal.ended) return;
      terminal.ended = true;
      const failed = !terminal.size && code ? /No module named|cannot import/.test(errors) ? 'Thiếu thư viện pywinpty. Đóng rồi chạy lại run.bat để cài.' : 'Không mở được terminal. Cần Python 3.11 trở lên.' : '';
      emit(rootId, { type: 'exit', term: terminal.id, code, message: failed });
      setTimeout(() => terminals.delete(terminal.id), 60_000).unref();
    };
    child.stdout.setEncoding('utf8').on('data', chunk => {
      const lines = (rest + chunk).split('\n');
      rest = lines.pop();
      for (const line of lines) {
        let message; try { message = JSON.parse(line); } catch { continue; }
        if (message.d) {
          terminal.kept.push(message.d); terminal.size += message.d.length;
          while (terminal.size > KEEP_OUTPUT && terminal.kept.length > 1) terminal.size -= terminal.kept.shift().length;
          emit(rootId, { type: 'term', term: terminal.id, seq: ++terminal.seq, data: message.d });
        } else if ('x' in message) end(message.x);
      }
    });
    child.stderr.setEncoding('utf8').on('data', chunk => { errors = (errors + chunk).slice(-2000); });
    child.stdin.on('error', () => {});
    child.on('error', () => end(-1));
    child.on('close', code => end(code ?? -1));
    terminals.set(terminal.id, terminal);
    return { id: terminal.id, title: terminal.title };
  }
  function terminalAction(rootId, root, body) {
    if (body.action === 'open') return openTerminal(rootId, root, body);
    const terminal = terminals.get(body.term);
    if (!terminal || terminal.rootId !== rootId) throw new Problem('Terminal này đã đóng.', 404);
    if (body.action === 'read') return { chunks: terminal.kept, seq: terminal.seq, ended: terminal.ended };
    if (body.action === 'close') terminal.child.stdin.end();
    else if (body.action === 'input' && typeof body.data === 'string') terminal.child.stdin.write(JSON.stringify({ d: Buffer.from(body.data).toString('base64') }) + '\n');
    else if (body.action === 'resize' && [body.cols, body.rows].every(v => Number.isInteger(v) && v > 1 && v < 1000)) terminal.child.stdin.write(JSON.stringify({ r: [body.cols, body.rows] }) + '\n');
    else throw new Problem('Không có thao tác này.');
    return {};
  }

  // -------------------------------------------------------------------- Python help, one process per folder
  const helpers = new Map(), HELP = new Set(['complete', 'hover', 'signature', 'definition', 'references', 'rename', 'symbols', 'problems', 'format']);
  function helper(root) {
    let h = helpers.get(root);
    if (h) return h;
    const child = spawn(python, ['-I', '-u', path.join(here, 'python_host.py'), root], {
      cwd: here, windowsHide: true, env: childEnv({ PYTHONUTF8: '1' }), stdio: ['pipe', 'pipe', 'ignore'] });
    h = { child, asked: new Map(), next: 1, idle: 0 };
    let rest = '';
    child.stdout.setEncoding('utf8').on('data', chunk => {
      const lines = (rest + chunk).split('\n');
      rest = lines.pop();
      for (const line of lines) { let m; try { m = JSON.parse(line); } catch { continue; } h.asked.get(m.id)?.(m); }
    });
    const gone = () => { if (helpers.get(root) === h) helpers.delete(root); for (const answer of h.asked.values()) answer({ error: 'stopped' }); };
    child.on('error', gone).on('exit', gone);
    child.stdin.on('error', () => {});
    helpers.set(root, h);
    return h;
  }
  async function pythonHelp(root, body) {
    if (!HELP.has(body.do) || typeof body.text !== 'string' || body.text.length > 1_000_000) throw new Problem('Yêu cầu không hợp lệ.');
    await locate(root, body.path);
    if (body.name !== undefined && !/^[\p{L}_][\p{L}\p{N}_]*$/u.test(body.name)) throw new Problem('Tên mới không hợp lệ.');
    const h = helper(root), id = h.next++;
    clearTimeout(h.idle);
    h.idle = setTimeout(() => h.child.kill(), 15 * 60_000).unref();
    const answer = await new Promise(resolve => {
      const late = setTimeout(() => { resolve({ error: 'slow' }); h.child.kill(); }, 30_000); // it answers one request at a time, so a stuck one would hold up the rest
      h.asked.set(id, m => { clearTimeout(late); resolve(m); });
      h.child.stdin.write(JSON.stringify({ id, do: body.do, path: body.path, text: body.text, line: Number(body.line) || 1, column: Number(body.column) || 0, name: body.name }) + '\n');
    });
    h.asked.delete(id);
    if (answer.tell) throw new Problem(answer.error, 409);
    return answer.error ? { result: null, off: answer.error === 'missing' } : { result: answer.result };
  }

  const READ = {
    tree: async (root, q) => { const entries = await tree(root, q.get('path') ?? ''); return { entries: entries.slice(0, 5000), more: Math.max(0, entries.length - 5000) }; },
    file: (root, q) => read(root, q.get('path')),
    stamp: async (root, q) => { const info = await stat(await locate(root, q.get('path'))).catch(() => null); return { stamp: info ? info.mtimeMs + ':' + info.size : '' }; },
    trash: async root => ({ items: await deleted(root) }),
    files: async root => ({ files: await list(root) }),
    search: (root, q, signal) => search(root, q, signal),
    git: root => status(root),
    show: (root, q) => show(root, q.get('path'), q.get('ref')),
    commit: (root, q) => commitFiles(root, q.get('commit')),
    branches: async root => ({ branches: await branches(root) }),
    changes: changesText,
    log: async (root, q) => { const name = q.get('path'); if (name) await locate(root, name); return { commits: await log(root, name) }; },
  };
  const WRITE = { save, replace, copy: copyEntry, create, move, remove, restore, git: gitAction, python: pythonHelp };

  async function route(request, url) {
    const name = url.pathname.slice('/api/ide/'.length), q = url.searchParams;
    try {
      if (request.method === 'GET') {
        if (name === 'grants') return reply({ grants: await loadGrants(true) });
        if (name === 'raw') {
          const root = await rootOf(q.get('id')), target = await locate(root, q.get('path')), type = IMAGES[path.extname(target).slice(1).toLowerCase()];
          if (!type || (await stat(target)).size > 25 * 1024 * 1024) throw new Problem('Không xem được tệp này.', 415);
          return new Response(await readFile(target), { headers: { 'Content-Type': type, 'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'no-store',
            'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; sandbox" } }); // an SVG opened on its own runs nothing
        }
        if (!Object.hasOwn(READ, name)) return reply({ error: 'Not found' }, 404);
        return reply(await READ[name](await rootOf(q.get('id')), q, request.signal));
      }
      if (request.method !== 'POST') return reply({ error: 'Method not allowed' }, 405);
      // Other sites may not change files or start programs through the user's browser.
      if (request.headers.get('Origin') !== origin) return reply({ error: 'Forbidden' }, 403);
      const body = await request.json().catch(() => null);
      if (!body || typeof body !== 'object') throw new Problem('Yêu cầu không hợp lệ.');
      if (name === 'grant') { const { path: folder } = await backend('POST', { path: typeof body.path === 'string' ? body.path : '' }); return reply({ path: folder, grants: await loadGrants(true) }); }
      if (name === 'open') return reply(await openRoot(body.path));
      const root = await rootOf(body.id);
      if (name === 'terminal') return reply(await terminalAction(body.id, root, body));
      if (!Object.hasOwn(WRITE, name)) return reply({ error: 'Not found' }, 404);
      return reply(await WRITE[name](root, body));
    } catch (error) {
      if (error instanceof Problem) return reply({ error: error.message, code: error.code }, error.status);
      const known = { ENOENT: ['Mục này không còn nữa.', 404], EACCES: ['Windows không cho phép truy cập mục này.', 403], EPERM: ['Windows không cho phép, hoặc tệp đang được mở ở nơi khác.', 403], EBUSY: ['Tệp đang được ứng dụng khác dùng.', 409], ENOTEMPTY: ['Đã có thư mục trùng tên.', 409], ENOTDIR: ['Đây không phải thư mục.', 409], ENOSPC: ['Ổ đĩa đã đầy.', 507] }[error.code];
      if (!known) console.error('IDE:', error);
      return reply({ error: known?.[0] ?? 'Có lỗi khi xử lý. Thử lại, hoặc mở lại AI Office.' }, known?.[1] ?? 500);
    }
  }
  async function stream(incoming, outgoing, url) {
    const rootId = url.searchParams.get('id');
    try { await rootOf(rootId); } catch (error) { outgoing.writeHead(error.status ?? 500).end(); return; }
    outgoing.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-store', Connection: 'keep-alive' });
    outgoing.write(': ready\n\n');
    const client = { rootId, out: outgoing }, beat = setInterval(() => outgoing.write(': beat\n\n'), 20_000);
    streams.add(client);
    follow(rootId);
    outgoing.on('close', () => {
      clearInterval(beat); streams.delete(client);
      const entry = roots.get(rootId);
      if (entry?.watcher && ![...streams].some(s => s.rootId === rootId)) { entry.watcher.close(); entry.watcher = null; }
    });
  }
  function close() {
    for (const t of terminals.values()) t.child.stdin.end();
    for (const h of helpers.values()) h.child.kill();
    for (const r of roots.values()) r.watcher?.close();
    for (const s of streams) s.out.end();
  }
  return { route, stream, close };
}

const TYPES = { js: 'text/javascript; charset=utf-8', css: 'text/css; charset=utf-8', ttf: 'font/ttf' };
const vendor = fileURLToPath(new URL('../public/vendor/', import.meta.url));
export async function vendorFile(name) {
  const type = TYPES[name.split('.').at(-1)];
  if (!type || !/^(?:[\w-]+\/)+[\w.-]+$/.test(name) || name.includes('..')) return new Response(null, { status: 404 });
  const file = await open(path.join(vendor, name)).catch(() => null);
  if (!file) return new Response(null, { status: 404 });
  try { return new Response(await file.readFile(), { headers: { 'Content-Type': type, 'Cache-Control': 'max-age=86400', 'X-Content-Type-Options': 'nosniff' } }); }
  finally { await file.close(); }
}
