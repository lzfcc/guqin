import {existsSync, readFileSync, writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import resultTools from '../src/guqin/result.js';

export const {draftsFromResult, fromReview, toReview} = resultTools;

function readJson(path) {
  return JSON.parse(readFileSync(path, 'utf8').replace(/^\uFEFF/, ''));
}

if (import.meta.main) {
  const [, , input, output, ...args] = process.argv;
  if (!input || !output || (args.length && (args.length !== 2 || args[0] !== '--refs'))) {
    throw new Error('node scripts/result.mjs <review.json> <result.json> [--refs <refs.json>]');
  }
  const legacy = fileURLToPath(new URL('../guqin-columns-review.json', import.meta.url));
  const review = readJson(resolve(input) === legacy && !existsSync(input)
    ? new URL('../data/reviews/guqin-columns-review.json', import.meta.url) : input);
  const needsRefs = review.columns?.some(column =>
    column.records.some(record => record.aiKind === '谱字' && record.evidence === undefined));
  let evidence;
  if (args.length) {
    evidence = readJson(args[1]);
  } else if (needsRefs) {
    const {default:columns} = await import('../data/samples/columns/columns.js');
    for (const column of review.columns) {
      const template = columns.find(item => item.id === column.id && item.source === column.source);
      if (!template || column.records.some(({id, originalPixelXYXY, aiKind, originalText}, index) =>
        id !== `${column.id}-${index+1}` ||
        JSON.stringify([...(originalPixelXYXY ?? []),aiKind,originalText]) !== JSON.stringify(template.rows[index]))) {
        throw new Error('非内置版面，请用 --refs 指定本次任务的谱例证据');
      }
    }
    evidence = readJson(new URL('../data/samples/columns/refs.json', import.meta.url));
  }
  const result = fromReview(review, evidence);
  writeFileSync(output, JSON.stringify(result, null, 2) + '\n', {flag:'wx'});
}
