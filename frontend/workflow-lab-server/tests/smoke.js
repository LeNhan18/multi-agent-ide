// Uses a running AI Office the way the page does. Start it first; ports come from the same variables.
const assert = require('node:assert/strict');
const { mkdtempSync, readFileSync, realpathSync, writeFileSync } = require('node:fs');
const { homedir } = require('node:os');
const path = require('node:path');
const { setTimeout: sleep } = require('node:timers/promises');

const site = 'http://127.0.0.1:' + (process.env.WORKFLOW_LAB_PORT || 8080);
const call = async (name, body) => {
  const response = await fetch(site + '/api/' + name, body && { method: 'POST', headers: { Origin: site, 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const data = await response.json();
  assert.ok(response.ok, name + ': ' + JSON.stringify(data));
  return data;
};

(async () => {
  const until = Date.now() + 600_000; // a first start installs the Python packages
  while (!(await fetch(site + '/workflow-lab/').then(r => r.ok, () => false))) { assert.ok(Date.now() < until, 'did not start'); await sleep(1000); }
  const status = await call('local/status');
  assert.ok(status.online && status.chat, JSON.stringify(status));
  assert.equal((await fetch(status.chatUrl)).status, 200);

  const folder = realpathSync(mkdtempSync(path.join(process.env.RUNNER_TEMP || homedir(), 'thử nghiệm ')));
  writeFileSync(path.join(folder, 'a.txt'), 'xin chào\r\n');
  await call('ide/grant', { path: folder });
  const { id } = await call('ide/open', { path: folder });
  const file = await call('ide/file?' + new URLSearchParams({ id, path: 'a.txt' }));
  assert.equal(file.text, 'xin chào\r\n');
  await call('ide/save', { id, path: 'a.txt', text: 'đã sửa\r\n', hash: file.hash });
  assert.equal(readFileSync(path.join(folder, 'a.txt'), 'utf8'), 'đã sửa\r\n');
  await call('ide/git', { id, action: 'init' });

  const { id: term } = await call('ide/terminal', { id, action: 'open', cols: 100, rows: 30 });
  const screen = async () => (await call('ide/terminal', { id, action: 'read', term })).chunks.map(c => Buffer.from(c, 'base64').toString()).join('');
  await sleep(3000);
  await call('ide/terminal', { id, action: 'resize', term, cols: 110, rows: 30 });
  await call('ide/terminal', { id, action: 'input', term, data: process.platform === 'win32' ? 'Get-Content a.txt -Encoding UTF8; "xo" + (1+1) + "ng"\r' : 'cat a.txt; echo xo$((1+1))ng\r' });
  let text = '';
  for (let n = 0; n < 60 && !text.includes('xo2ng'); n++) { await sleep(500); text = await screen(); }
  assert.match(text, /xo2ng/, 'terminal: ' + JSON.stringify(text));
  assert.match(text, /đã sửa/, 'terminal text: ' + JSON.stringify(text));
  await call('ide/terminal', { id, action: 'close', term });
  console.log('smoke ok');
})().catch(error => { console.error(error); process.exit(1); });
