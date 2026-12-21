(function(root, createResultTools) {
  const resultTools=createResultTools();
  if(typeof module!=='undefined' && module.exports) module.exports=resultTools;
  else root.GuqinResult=resultTools;
})(globalThis, function() {
  const coordinates = 'original-pixel-xyxy-exclusive';
  const verdicts = new Set(['未评','相符','部分相符','不符','需上下文','存疑']);
  const boundaries = new Set(['未评','合适','截断笔画','应与前框合并','应与后框合并','应拆开','非谱字或误检','存疑']);

  function validateReview(id, kind, review) {
    if (!boundaries.has(review?.boundary) || typeof review.reading !== 'string' ||
        typeof review.notes !== 'string' || !verdicts.has(review.verdicts?.direct) ||
        (kind === '谱字' ? !verdicts.has(review.verdicts.retrieval) : review.verdicts.retrieval !== undefined)) {
      throw new Error(`评审记录或判定无效: ${id}`);
    }
  }

  function fromReview(data, evidenceByRecord) {
    if (data.version !== 'guqin:columns:20261221:v2' || !Array.isArray(data.columns)) {
      throw new Error('仅支持分框评审页的 v2 导出');
    }
    const ids = new Set();
    const columns = data.columns.map(({id:columnId, source, title, note, imageSize, records}) => ({
      ...(columnId ? {id:columnId} : {}), source, title, note,
      imageSize: validateImageSize(imageSize),
      regions: records.map(record => {
        const {id, originalPixelXYXY: box, aiKind: kind, originalText, aiText, reviewHint,
          originalVerdict, verdict, boundary, reading, notes} = record;
        if (!id || ids.has(id)) throw new Error(`缺少或重复的框号: ${id}`);
        ids.add(id);
        if (!Array.isArray(box) || box.length !== 4 || !box.every(Number.isSafeInteger) ||
            box[0] < 0 || box[1] < 0 || box[2] <= box[0] || box[3] <= box[1] ||
            (imageSize && (box[2] > imageSize[0] || box[3] > imageSize[1]))) {
          throw new Error(`无效坐标: ${id}`);
        }
        const aided = kind === '谱字';
        if (typeof originalText !== 'string' || typeof aiText !== 'string' ||
            (aided && (typeof reviewHint !== 'string' ||
              (record.aidedVerdict !== undefined && record.aidedVerdict !== verdict))) ||
            (!aided && aiText !== originalText)) {
          throw new Error(`试读记录不完整: ${id}`);
        }
        const candidates = [{method:'direct', text:originalText}];
        const verdicts = {direct:aided ? originalVerdict : verdict};
        if (aided) {
          candidates.push({
            method:'retrieval', text:aiText, hint:reviewHint,
            evidence: evidenceFor(id, record.evidence, evidenceByRecord)
          });
          verdicts.retrieval = verdict;
        }
        const review = {boundary, verdicts, reading, notes};
        validateReview(id, kind, review);
        return {id, kind, box, candidates, review};
      })
    }));
    return {version:'guqin.result/0.1', coordinates, columns};
  }

  function toReview(result) {
    if (result.version !== 'guqin.result/0.1' || !Array.isArray(result.columns)) {
      throw new Error('仅支持 guqin.result/0.1 标准结果');
    }
    if (result.coordinates !== coordinates) throw new Error('不支持的坐标约定');
    return {
      version:'guqin:columns:20261221:v2',
      columns:result.columns.map(column => ({
        id:column.id, source:column.source, title:column.title, note:column.note,
        imageSize:validateImageSize(column.imageSize),
        records:column.regions.map(region => {
          const aided = region.kind === '谱字';
          const [direct, retrieval] = Array.isArray(region.candidates) ? region.candidates : [];
          if (direct?.method !== 'direct' || typeof direct.text !== 'string' ||
              region.candidates.length !== (aided ? 2 : 1) ||
              (aided && (retrieval?.method !== 'retrieval' || typeof retrieval.text !== 'string' ||
                typeof retrieval.hint !== 'string'))) {
            throw new Error(`候选缺失或不匹配: ${region.id}`);
          }
          const {review} = region;
          validateReview(region.id, region.kind, review);
          const {verdicts} = review;
          const record = {
            id:region.id, originalPixelXYXY:region.box, aiKind:region.kind,
            originalText:direct.text, aiText:retrieval?.text ?? direct.text,
            boundary:review.boundary, verdict:retrieval ? verdicts.retrieval : verdicts.direct,
            reading:review.reading, notes:review.notes
          };
          if (retrieval) {
            record.reviewHint = retrieval.hint;
            record.evidence = evidenceFor(region.id, retrieval.evidence);
            record.originalVerdict = verdicts.direct;
            record.aidedVerdict = verdicts.retrieval;
          }
          return record;
        })
      }))
    };
  }

  function draftsFromResult(result, sourceColumns) {
    const review = toReview(result);
    if (review.columns.length !== sourceColumns.length) {
      throw new Error('结果列数与评审页不匹配');
    }
    const drafts = {__imageSizes:{}};
    for (const [index, sourceColumn] of sourceColumns.entries()) {
      const column = review.columns[index];
      if (column.id !== sourceColumn.id || column.source !== sourceColumn.source ||
          column.title !== sourceColumn.title || typeof column.note !== 'string' ||
          column.records.length !== sourceColumn.rows.length) {
        throw new Error(`结果列不匹配: ${sourceColumn.id}`);
      }
      const previous = drafts.__imageSizes[column.source];
      if (previous !== undefined && JSON.stringify(previous) !== JSON.stringify(column.imageSize)) {
        throw new Error(`同页原图尺寸不一致: ${column.id}`);
      }
      drafts[sourceColumn.id] = column.note;
      drafts.__imageSizes[sourceColumn.source] = column.imageSize;
      column.records.forEach((record, index) => {
        const row = sourceColumn.rows[index];
        if (record.id !== `${sourceColumn.id}-${index+1}` ||
            record.aiKind !== row[4] ||
            JSON.stringify(record.originalPixelXYXY) !== JSON.stringify(row.slice(0,4)) ||
            record.originalText !== row[5] ||
            (column.imageSize && (row[2] > column.imageSize[0] || row[3] > column.imageSize[1]))) {
          throw new Error(`结果框与评审页不匹配: ${record.id}`);
        }
        const draft = {
          boundary:record.boundary, verdict:record.verdict,
          reading:record.reading, notes:record.notes
        };
        if (record.originalVerdict !== undefined) {
          Object.assign(draft, {
            originalVerdict:record.originalVerdict, aidedVerdict:record.aidedVerdict,
            aiText:record.aiText, reviewHint:record.reviewHint, evidence:record.evidence
          });
        }
        drafts[record.id] = draft;
      });
    }
    return drafts;
  }

  function validateImageSize(imageSize) {
    if (imageSize === undefined || imageSize === null) return null;
    if (!Array.isArray(imageSize) || imageSize.length !== 2 ||
        !imageSize.every(value => Number.isSafeInteger(value) && value > 0)) {
      throw new Error('无效原图尺寸');
    }
    return imageSize;
  }

  function evidenceFor(id, evidence, evidenceByRecord) {
    let items;
    if (evidence !== undefined) {
      if (!Array.isArray(evidence) || evidence.some(item =>
        !item || typeof item.id !== 'string' || !item.id.trim() ||
        typeof item.label !== 'string' || !item.label.trim())) {
        throw new Error(`无效谱例证据: ${id}`);
      }
      items = evidence;
    } else {
      const refs = evidenceByRecord?.[id];
      if (refs === undefined) throw new Error(`缺少谱例证据: ${id}`);
      items = Object.entries(refs).map(([label, index]) => {
        if (!label.trim() || !Number.isSafeInteger(index) || index < 1) {
          throw new Error(`无效谱例编号: ${id}`);
        }
        return {id:`twg-${index}.jpg`, label};
      });
    }
    if (items.length === 0) throw new Error(`缺少谱例证据: ${id}`);
    return items;
  }

  return {draftsFromResult, fromReview, toReview};
});
