import {readFileSync, writeFileSync} from 'node:fs';

export function fromReview(data) {
  if (data.version !== 'guqin:columns:20261221:v2' || !Array.isArray(data.columns)) {
    throw new Error('仅支持分框评审页的 v2 导出');
  }
  const ids = new Set();
  const columns = data.columns.map(({id:columnId, source, title, note, records}) => ({
    ...(columnId ? {id:columnId} : {}), source, title, note,
    regions: records.map(record => {
      const {id, originalPixelXYXY: box, aiKind: kind, originalText, aiText, reviewHint,
        originalVerdict, verdict, boundary, reading, notes} = record;
      if (!id || ids.has(id)) throw new Error(`缺少或重复的框号: ${id}`);
      ids.add(id);
      if (!Array.isArray(box) || box.length !== 4 || !box.every(Number.isSafeInteger) ||
          box[0] < 0 || box[1] < 0 || box[2] <= box[0] || box[3] <= box[1]) {
        throw new Error(`无效坐标: ${id}`);
      }
      const aided = kind === '谱字';
      if (typeof originalText !== 'string' || typeof aiText !== 'string' ||
          (aided && !originalVerdict) || (!aided && aiText !== originalText)) {
        throw new Error(`试读记录不完整: ${id}`);
      }
      const candidates = [{method:'direct', text:originalText}];
      const verdicts = {direct:aided ? originalVerdict : verdict};
      if (aided) {
        candidates.push({method:'retrieval', text:aiText, hint:reviewHint});
        verdicts.retrieval = verdict;
      }
      return {id, kind, box, candidates, review:{boundary, verdicts, reading, notes}};
    })
  }));
  return {version:'guqin.result/0.1', coordinates:'original-pixel-xyxy-exclusive', columns};
}

if (import.meta.main) {
  const [, , input, output] = process.argv;
  if (!input || !output) throw new Error('node scripts/result.mjs <review.json> <result.json>');
  const result = fromReview(JSON.parse(readFileSync(input, 'utf8').replace(/^\uFEFF/, '')));
  writeFileSync(output, JSON.stringify(result, null, 2) + '\n', {flag:'wx'});
}