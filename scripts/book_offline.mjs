import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { checkBook } from './book_gate.mjs';

const root = new URL('../', import.meta.url);
const html = readFileSync(new URL('index.html', root), 'utf8');
const bundles = [];
for (const [edition, attr] of [['sqmp', 'baseline'], ['wzz', 'wzz']]) {
  const baseline = html.match(new RegExp(`data-${attr}="(${edition}-v\\d+)"`))?.[1];
  if (!baseline) throw new Error(`首页缺少有效的 ${edition} 基线版本`);
  const book = JSON.parse(readFileSync(new URL(`data/baselines/${baseline}.json`, root), 'utf8'));
  if (edition !== 'sqmp') checkBook(edition, baseline, book);
  bundles.push({edition,baseline,book});
}
for (const {edition,baseline,book} of bundles) {
  const output = new URL(`output/${edition}/`, root);
  mkdirSync(output, {recursive:true});
  writeFileSync(new URL(`${baseline}.js`, output), `const book = ${JSON.stringify(book)};\n`);
  console.log(`已生成离线数据：output/${edition}/${baseline}.js`);
}
