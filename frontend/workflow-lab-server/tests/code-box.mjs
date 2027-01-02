// Colours in code blocks: every character stays, and nothing becomes HTML.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import vm from 'node:vm';

const source = await readFile(new URL('../../public/shared-chat/code.js', import.meta.url), 'utf8');
const el = (tag, props = {}, ...kids) => ({ tag, ...props, kids, closest: () => null });
const codeBox = vm.runInNewContext(source + ';codeBox', { el, iconButton: () => el('button'), copy() {}, console });
const text = (node) => typeof node === 'string' ? node : node.textContent ?? node.kids.map(text).join('');
const parts = (code, lang) => codeBox(code, lang).kids[1].kids[0].kids;
const kinds = (code, lang) => Object.fromEntries(parts(code, lang).filter((p) => p.className).map((p) => [p.textContent, p.className.slice(2)]));

const samples = {
  python: 'def tax(x):  # thuế\n    """Trả tiền"""\n    return x * 0.08 if x is not None else "a\\"b"\n',
  ts: "const u = `a ${b}`; // https://x.vn\nawait go('it\\'s');", json: '{"tên": "a", "n": -1.5e3, "ok": true}',
  html: '<!-- x --><b class="a">1 < 2</b><script>alert(1)</script>', sql: "select a from b group by c -- hết", bash: 'echo "a" # b\nurl#not',
  diff: '--- a\n+++ b\n@@ -1 +1 @@\n-x\n+y\n z', css: 'a { color: #fff; margin: 2px } /* x */', '': 'plain <b> text', 'c++': '#include <a>\nint main() {}', lạ: 'x = "y',
};
for (const [lang, code] of Object.entries(samples)) assert.equal(parts(code, lang).map(text).join(''), code.replace(/\n$/, ''), lang);
assert.deepEqual(kinds(samples.python, 'py'), { def: 'k', tax: 'f', '# thuế': 'c', '"""Trả tiền"""': 'c', return: 'k', 0.08: 'n', if: 'k', is: 'k', not: 'k', None: 'k', else: 'k', '"a\\"b"': 's' });
assert.equal(kinds(samples.json, 'json')['"tên"'], 'f');
assert.equal(kinds(samples.sql, 'sql').group, 'k');
assert.equal(kinds(samples.diff, 'diff')['+y\n'], 'add');
assert.equal(parts('x'.repeat(70000), 'js').length, 1);
for (const evil of ['"'.repeat(3000), '/*'.repeat(3000), "'\\".repeat(3000), 'a('.repeat(5000), '<'.repeat(5000)]) {
  for (const lang of ['js', 'python', 'html', 'sql', 'bash']) { const began = Date.now(); parts(evil, lang); assert.ok(Date.now() - began < 400, lang + ' is slow'); }
}
console.log('PASS code blocks: text kept, colours, hostile input stays fast');
