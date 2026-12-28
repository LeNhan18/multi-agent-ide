import assert from 'node:assert/strict';
import handler from '../handler.mjs';
import { createCliAccounts } from '../cli-accounts.mjs';

const origin = 'http://127.0.0.1:8080';
const calls = [];
let reply = () => Response.json([]);
const cli = createCliAccounts(origin, { port: 8123, fetcher: async (url, options) => { calls.push([url, options]); return reply(); } });
const go = (path, method = 'GET', from = origin) => {
  const url = new URL(origin + '/api/local/cli/' + path);
  return cli.route(new Request(url, { method, headers: method === 'POST' ? { Origin: from } : {} }), url);
};

reply = () => Response.json([{ id: 'claude', installed: true, signed_in: true, email: 'a@b.c' }]);
assert.equal((await (await go('accounts')).json()).accounts[0].email, 'a@b.c');
reply = () => new Response(null, { status: 202 });
assert.equal((await go('claude/sign-in', 'POST')).status, 200);
assert.deepEqual([calls.at(-1)[0], calls.at(-1)[1].method, calls.at(-1)[1].headers['X-AI-Office']],
  ['http://127.0.0.1:8123/api/chat/logins/claude', 'POST', '1']);
const before = calls.length;
assert.equal((await go('claude/sign-in', 'POST', 'https://evil.example')).status, 403);
assert.equal((await go('claude/sign-in')).status, 403);
assert.equal((await go('__proto__/sign-in', 'POST')).status, 404);
assert.equal(calls.length, before);
reply = () => { throw new TypeError('down'); };
assert.deepEqual(await (await go('accounts')).json(), { online: false, accounts: [] });
assert.equal((await go('gemini/sign-in', 'POST')).status, 503);

const plan = accountId => handler.fetch(new Request(origin + '/api/ai/task-plan', {
  method: 'POST', headers: { Origin: origin, 'oai-authenticated-user-id': 'local-owner' },
  body: JSON.stringify({ prompt: 'Soát mã', squad: 'engineering', role: 0, accountId }),
}), {}, cli);
reply = () => Response.json({ text: JSON.stringify({ title: 'T', criteria: 'C', risk: 'R', next: 'N', priority: 'Cao', hours: 2 }) });
const result = await (await plan('cli-claude')).json();
assert.deepEqual([result.plan.title, result.model, result.provenance.provider], ['T', 'Claude Code', 'anthropic']);
assert.equal(JSON.parse(calls.at(-1)[1].body).provider, 'claude');
assert.equal((await plan('cli-other')).status, 400);
reply = () => Response.json({ detail: 'x' }, { status: 401 });
assert.deepEqual(await (await plan('cli-gemini')).json(), { status: 'account_missing' });
console.log('PASS CLI accounts: sign-in routes, same-origin guard, planning through a signed-in CLI');
