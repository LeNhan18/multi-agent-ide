// The two programs behind the window: the Python backend and the page server. Both end when their input closes.
const { spawn, execFile } = require('node:child_process');
const { randomBytes } = require('node:crypto');
const fs = require('node:fs');
const http = require('node:http');
const net = require('node:net');
const os = require('node:os');
const path = require('node:path');

const HOST = '127.0.0.1';
const windows = process.platform === 'win32';

const get = (url, wait = 2000) => new Promise(ok => {
  const request = http.get(url, { timeout: wait }, answer => {
    let text = ''; answer.setEncoding('utf8').on('data', part => { text += part; }).on('end', () => ok({ status: answer.statusCode, text }));
  });
  request.on('timeout', () => request.destroy()).on('error', () => ok(null));
});
const free = port => new Promise(ok => {
  const probe = net.createServer().once('error', () => ok(false));
  probe.listen(port, HOST, () => probe.close(() => ok(true)));
});

// An app opened from the desktop does not get the PATH that a terminal has, and the AI programs are found through it
async function searchPath() {
  const home = os.homedir(), found = (process.env.PATH || '').split(path.delimiter);
  if (!windows) {
    const shell = process.env.SHELL || (process.platform === 'darwin' ? '/bin/zsh' : '/bin/bash');
    const said = await new Promise(ok => execFile(shell, ['-ilc', 'printf "\\n@@%s@@" "$PATH"'], { timeout: 6000, env: { ...process.env, DISABLE_AUTO_UPDATE: 'true' } }, (_, out) => ok(out || '')).stdin?.end());
    found.unshift(...(/@@(.*)@@/s.exec(said)?.[1] || '').split(':'));
    found.push(path.join(home, '.local/bin'), '/opt/homebrew/bin', '/usr/local/bin', path.join(home, '.npm-global/bin'), '/usr/bin', '/bin');
  }
  return [...new Set(found.filter(Boolean))].join(path.delimiter);
}

function officeTools(root, port) {
  const tools = JSON.parse(fs.readFileSync(path.join(root, 'config/office-tools.json'), 'utf8'));
  return JSON.stringify(Object.entries(tools).map(([id, { name, tools: allowed }]) => ({
    id, name: name + ' (local)', url: `http://${HOST}:${port}/mcp/${id}`, tokenEnv: 'MCP_OFFICE_TOKEN', grants: { 'general:0': allowed },
  })));
}

// 8080 and 8000 like run.bat, so its settings carry over; a programmer may have those in use, then a fixed other pair
async function choosePorts() {
  const page = Number(process.env.WORKFLOW_LAB_PORT || 8080), backend = Number(process.env.AI_OFFICE_BACKEND_PORT || 8000);
  const [health, site] = await Promise.all([get(`http://${HOST}:${backend}/health`), get(`http://${HOST}:${page}/workflow-lab/`)]);
  if (health?.text.replace(/\s/g, '') === '{"status":"ok"}' && site?.text.includes('AI Office')) return { page, backend, running: true };
  for (const [a, b] of [[page, backend], [47880, 47800], [47881, 47801], [47882, 47802]]) if (await free(a) && await free(b)) return { page: a, backend: b };
  throw Error('Các cổng 8000 và 8080 đang bận. Hãy đóng chương trình đang dùng chúng rồi mở lại.');
}

async function start({ root, python, data, extra = {}, onExit }) {
  const ports = await choosePorts(), url = `http://${HOST}:${ports.page}/workflow-lab/`;
  if (ports.running) return { url, stop: async () => {}, own: false };
  const word = process.env.MCP_WORD_WORKSPACE || path.join(data, 'word');
  fs.mkdirSync(word, { recursive: true });
  const token = randomBytes(32).toString('base64url');
  const env = { ...process.env, PATH: await searchPath(), MCP_WORD_WORKSPACE: word, MCP_BRIDGE_TOKEN: token, MCP_OFFICE_TOKEN: token, MCP_ALLOW_LOOPBACK: 'true',
    AI_OFFICE_PYTHON: python, AI_OFFICE_BACKEND_PORT: String(ports.backend), WORKFLOW_LAB_PORT: String(ports.page), ...extra };
  if (windows) for (const name of Object.keys(env)) if (name !== 'PATH' && name.toUpperCase() === 'PATH') delete env[name];
  env.MCP_SERVERS_JSON = process.env.MCP_SERVERS_JSON || officeTools(root, ports.backend);
  for (const name of ['PYTHONHOME', 'PYTHONPATH', 'PYTHONUTF8', 'APPDIR', 'APPIMAGE', 'ARGV0']) delete env[name];

  const programs = [];
  let stopping = false;
  const run = (name, command, args, more = {}) => {
    const log = path.join(data, name + '.log'), out = fs.openSync(log, 'w');
    const child = spawn(command, args, { cwd: data, env: { ...env, ...more }, stdio: ['pipe', out, out], windowsHide: true });
    fs.closeSync(out);
    child.stdin.on('error', () => {});
    child.log = log; child.gone = new Promise(ok => { child.on('exit', ok); child.on('error', ok); });
    child.gone.then(() => { child.ended = true; if (!stopping) onExit?.(name, tail(log)); });
    programs.push(child); return child;
  };
  const ready = async (child, address) => {
    for (const until = Date.now() + 120_000; Date.now() < until;) {
      if (child.ended) throw Error(tail(child.log) || 'Chương trình tắt trước khi khởi động xong.');
      if ((await get(address))?.status === 200) return;
      await new Promise(ok => setTimeout(ok, 150));
    }
    throw Error('Không khởi động được trong 2 phút.');
  };
  const stop = async () => {
    stopping = true;
    for (const child of programs) child.stdin.end();
    await Promise.race([Promise.all(programs.map(c => c.gone)), new Promise(ok => setTimeout(ok, 6000))]);
    for (const child of programs) if (!child.ended) child.kill('SIGKILL');
  };
  try {
    const backend = run('backend', python, ['-I', '-X', 'utf8', path.join(root, 'backend/desktop.py'), String(ports.backend)]);
    // Electron carries Node, so none has to be installed
    const pages = run('pages', process.execPath, [path.join(root, 'frontend/workflow-lab-server/local.mjs')],
      { ELECTRON_RUN_AS_NODE: '1', AI_OFFICE_STOP_WITH_INPUT: '1', WORKFLOW_LAB_PROJECT_ROOT: process.env.WORKFLOW_LAB_PROJECT_ROOT || os.homedir() });
    await Promise.all([ready(backend, `http://${HOST}:${ports.backend}/health`), ready(pages, url)]);
  } catch (error) { await stop(); throw error; }
  return { url, stop, own: true };
}
const tail = log => { try { return fs.readFileSync(log, 'utf8').trim().split('\n').slice(-12).join('\n'); } catch { return ''; } };

module.exports = { start };
