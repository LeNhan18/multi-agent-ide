import assert from 'node:assert/strict';
import { createStatus } from '../status.mjs';

const data = {
  '/health': { status: 'ok' }, '/api/chat/providers': [{ id: 'claude', installed: true, command: 'claude' }],
  '/api/chat/sessions': [{ title: 'riêng tư' }], '/api/chat/memories': [{ text: 'bí mật' }, {}],
  '/api/chat/home': { recent: [{ id: 'a', title: 'Báo giá' }], usage: [] },
  '/api/chat/skills': [{ enabled: true, body: 'x' }, { enabled: false }],
};
const status = (fetcher) => createStatus({ port: 8123, fetcher })().then((response) => response.json());
const ok = await status(async (url, options) => {
  assert.equal(options.headers['X-AI-Office'], '1');
  return Response.json(data[new URL(url).pathname]);
});
assert.deepEqual(ok, {
  online: true, chatUrl: 'http://127.0.0.1:8123/chat',
  chat: { providers: [{ id: 'claude', installed: true }], sessions: 1, memories: 2, skills: 1, recent: [{ id: 'a', title: 'Báo giá' }], usage: [] },
});
assert.deepEqual(await status(async () => { throw new Error('down'); }), { online: false, chat: null, chatUrl: 'http://127.0.0.1:8123/chat' });
const older = await status(async (url) => url.endsWith('/health') ? Response.json({ status: 'ok' }) : new Response(null, { status: 404 }));
assert.equal(older.online && older.chat, null);
console.log('PASS status: titles and counts only, offline backend, backend without chat');
