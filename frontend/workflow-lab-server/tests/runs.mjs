import assert from 'node:assert/strict';
import { createRuns } from '../runs.mjs';

const id = 'a'.repeat(32), calls = [];
let reply = () => Response.json([{ id }]);
const runs = createRuns({ port: 8123, fetcher: async (url, options) => { calls.push([url, options]); return reply(); } });
const go = async (path) => { const response = await runs(new URL('http://127.0.0.1:8080/api/local/runs' + path)); return [response.status, await response.json()]; };

assert.deepEqual(await go(''), [200, { online: true, runs: [{ id }] }]);
reply = () => Response.json({ run: { id }, events: [] });
assert.deepEqual(await go('/' + id + '?after=7'), [200, { online: true, run: { id }, events: [] }]);
assert.equal(calls.at(-1)[0], 'http://127.0.0.1:8123/api/chat/runs/' + id + '?after=7');
assert.equal(calls.at(-1)[1].headers['X-AI-Office'], '1');
const before = calls.length;
assert.equal((await go('/../memories'))[0], 404);
assert.equal((await go('/' + id + '?after=1%26x'))[0], 404);
assert.equal(calls.length, before);
reply = () => { throw new TypeError('down'); };
assert.deepEqual(await go(''), [503, { online: false }]);
console.log('PASS runs: list, events after an id, bad ids refused, offline backend');
