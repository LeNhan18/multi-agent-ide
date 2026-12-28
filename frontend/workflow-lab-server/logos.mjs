// Service logos, taken unmodified from each vendor's own site the first time they are needed.
// They are cached in the user's home folder, not committed: the marks belong to their owners.
// To use another file, put <id>.svg or <id>.png in that folder.
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { homedir } from 'node:os';
import { join } from 'node:path';

const OFFICE = 'https://res-1.cdn.office.net/files/fabric-cdn-prod_20230815.002/assets/brand-icons/product/svg/';
const SOURCES = {
  word: OFFICE + 'word_48x1.svg',
  outlook: OFFICE + 'outlook_48x1.svg',
  notion: 'https://www.notion.com/front-static/logo-ios.png',
  playwright: 'https://playwright.dev/img/playwright-logo.svg',
  docling: 'https://docling-project.github.io/docling/assets/logo.svg',
  docker: 'https://raw.githubusercontent.com/docker/docs/5103ce13ce3cd0bf242f0bc278d2fe2f50e21e60/static/assets/images/favicon-192x192.png',
};
const TYPES = { svg: 'image/svg+xml', png: 'image/png' };
const MAX_BYTES = 512 * 1024;

function kind(bytes) {
  if (bytes.subarray(0, 8).equals(Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]))) return 'png';
  return /^\s*(?:<\?xml[^>]*>\s*)?(?:<!--[\s\S]*?-->\s*)*(?:<!DOCTYPE svg[^>]*>\s*)?<svg[\s>]/i.test(bytes.subarray(0, 4096).toString('utf8')) ? 'svg' : null;
}

export function createLogos({ folder = join(homedir(), '.ai-office', 'logos'), fetcher = fetch } = {}) {
  const pending = new Map();
  async function load(id) {
    for (const type of Object.keys(TYPES)) {
      try { return { type, bytes: await readFile(join(folder, id + '.' + type)) }; } catch {}
    }
    try {
      const response = await fetcher(SOURCES[id], { redirect: 'error', signal: AbortSignal.timeout(8000) });
      if (!response.ok) throw new Error('HTTP ' + response.status);
      const bytes = Buffer.from(await response.arrayBuffer());
      const type = bytes.length <= MAX_BYTES ? kind(bytes) : null;
      if (!type) throw new Error('not an SVG or PNG under 512 KB');
      try {
        await mkdir(folder, { recursive: true });
        await writeFile(join(folder, id + '.' + type), bytes);
      } catch {} // still usable without the cache
      return { type, bytes };
    } catch (error) {
      console.warn(`Logo ${id}: ${error.cause?.code ?? error.message}. Put ${id}.svg or ${id}.png in ${folder} to use your own file.`);
      return null;
    }
  }
  return async (id) => {
    if (!Object.hasOwn(SOURCES, id)) return new Response(null, { status: 404 });
    if (!pending.has(id)) pending.set(id, load(id).finally(() => pending.delete(id)));
    const logo = await pending.get(id);
    // No logo is normal when offline; the page then shows a neutral icon.
    if (!logo) return new Response(null, { status: 204, headers: { 'Cache-Control': 'no-store' } });
    return new Response(logo.bytes, { headers: {
      'Content-Type': TYPES[logo.type], 'Cache-Control': 'private, max-age=86400', 'X-Content-Type-Options': 'nosniff',
      'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; sandbox",
    } });
  };
}
