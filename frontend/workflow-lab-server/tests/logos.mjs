import assert from 'node:assert/strict';
import { mkdtemp, readdir, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createLogos } from '../logos.mjs';

console.warn = () => {}; // failures are expected below
const folder = await mkdtemp(join(tmpdir(), 'logos-'));
try {
  let calls = 0, body = '<svg xmlns="http://www.w3.org/2000/svg"/>';
  const logos = createLogos({ folder, fetcher: async () => { calls++; return new Response(body); } });
  const [a, b] = await Promise.all([logos('word'), logos('word')]);
  assert.equal(a.headers.get('content-type'), 'image/svg+xml');
  assert.match(a.headers.get('content-security-policy'), /sandbox/);
  assert.equal(await b.text(), body);
  assert.equal((await logos('word')).status, 200);
  assert.equal(calls, 1);                                        // shared request, then cache
  body = '<html><script>alert(1)</script></html>';
  assert.equal((await logos('notion')).status, 204);             // not an image
  assert.equal((await logos('docker')).status, 204);
  await writeFile(join(folder, 'docker.svg'), '<svg/>');
  assert.equal((await logos('docker')).status, 200);             // supplied by the user
  for (const id of ['../word', 'constructor', 'x']) assert.equal((await logos(id)).status, 404);
  assert.deepEqual((await readdir(folder)).sort(), ['docker.svg', 'word.svg']);
  const offline = createLogos({ folder, fetcher: async () => { throw new Error('offline'); } });
  assert.equal((await offline('outlook')).status, 204);
  console.log('PASS logos: official source, cache, type check, user file, unknown ids, offline');
} finally {
  await rm(folder, { recursive: true, force: true });
}
