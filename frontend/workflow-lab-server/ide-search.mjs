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

// As in JavaScript: $12 is group 12, or group 1 and a 2 when there are fewer groups.
function groupText(found, digits, all) {
  const n = Number(digits), first = Number(digits[0]);
  if (n && n < found.length) return found[n] ?? '';
  return digits.length === 2 && first && first < found.length ? (found[first] ?? '') + digits[1] : all;
}
// Replacing: hand back each file's new text and what it was, and leave the writing to the main thread.
if (replacement !== undefined) {
  for (const name of files) {
    const before = await text(name);
    if (before === null) continue;
    // Line by line and without empty matches, exactly as the search shows them
    let count = 0;
    const after = before.split(/(\r?\n)/).map((line, n) => {
      if (n % 2) return line;
      let out = '', at = 0;
      for (const found of line.matchAll(pattern)) {
        if (!found[0].length) continue;
        count++;
        const names = found.groups ?? {};
        out += line.slice(at, found.index) + (regex ? replacement.replace(/\$(?:(\$)|(&)|(\d{1,2})|<([^>]+)>)/g, (all, dollar, whole, group, name) =>
          dollar ? '$' : whole ? found[0] : group ? groupText(found, group, all) : names[name] ?? '') : replacement);
        at = found.index + found[0].length;
      }
      return out + line.slice(at);
    }).join('');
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
        if (!found[0].length) continue;
        if (total >= maxMatches) break;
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
