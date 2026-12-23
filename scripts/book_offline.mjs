import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';

const root = new URL('../', import.meta.url);
const html = readFileSync(new URL('index.html', root), 'utf8');
const baseline = html.match(/data-baseline="(sqmp-v\d+)"/)?.[1];
if (!baseline) throw new Error('首页缺少有效的谱本基线版本');

const book = JSON.parse(readFileSync(new URL(`data/baselines/${baseline}.json`, root), 'utf8'));
const output = new URL('output/sqmp/', root);
mkdirSync(output, {recursive:true});
writeFileSync(new URL(`${baseline}.js`, output), `const book = ${JSON.stringify(book)};\n`);
console.log(`已生成离线数据：output/sqmp/${baseline}.js`);
