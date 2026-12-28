// Search in files, in its own thread so a slow pattern can be stopped.
import { parentPort, workerData } from 'node:worker_threads';
import { open } from 'node:fs/promises';
import path from 'node:path';

const { root, files, query, matchCase, word, regex, maxBytes, maxMatches, replacement } = workerData;
const escaped = regex ? query : query.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const pattern = new RegExp(word ? '(?<![\\p{L}\\p{M}\\p{N}_])(?:' + escaped + ')(?![\\p{L}\\p{M}\\p{N}_])' : escaped, matchCase ? 'gu' : 'giu');
let total = 0, large = 0;

async function text(name) {
  const file = await open(path.join(root, name)).catch(() => null);
  if (!file) return null;
  try {
    const { size } = await file.stat();
    if (size > maxBytes) large++;
    if (!size || size > maxBytes) return null;
    const data = await file.readFile();
    return data.subarray(0, 8192).includes(0) ? null : data.toString('utf8');
  } catch { return null; } finally { await file.close(); }
}

// Replacing: hand back each file's new text and what it was, and leave the writing to the main thread.
if (replacement !== undefined) {
  for (const name of files) {
    const before = await text(name);
    if (before === null) continue;
    const count = [...before.matchAll(pattern)].length;
    const after = before.replace(pattern, regex ? replacement : () => replacement);
    if (count && after !== before) parentPort.postMessage({ path: name, before, after, count });
  }
  parentPort.postMessage({ done: true });
}
const queue = (replacement === undefined ? files : []).values();
async function work() {
  for (const name of queue) {
    if (total >= maxMatches) return;
    const matches = [];
    const lines = (await text(name))?.split(/\r?\n/) ?? [];
    for (let line = 0; line < lines.length && total < maxMatches; line++) {
      for (const found of lines[line].matchAll(pattern)) {
        if (!found[0].length || total >= maxMatches) break;
        total++;
        const from = Math.max(0, found.index - 60);
        matches.push({ line: line + 1, column: found.index + 1, length: found[0].length,
          before: lines[line].slice(from, found.index).trimStart(), hit: found[0].slice(0, 200),
          after: lines[line].slice(found.index + found[0].length, found.index + found[0].length + 160) });
      }
    }
    if (matches.length) parentPort.postMessage({ path: name, matches });
  }
}
await Promise.all(Array.from({ length: 12 }, work));
if (replacement === undefined) parentPort.postMessage({ done: true, cut: total >= maxMatches, large });
