import {createHash} from 'node:crypto';
import {isDeepStrictEqual} from 'node:util';
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';

const root = new URL('../', import.meta.url);
const read = path => readFileSync(new URL(path, root));
const json = path => JSON.parse(read(path));
const digest = data => createHash('sha256').update(data).digest('hex');
const same = (a,b) => JSON.stringify(a) === JSON.stringify(b);

function requireEvidence(condition, message) {
  if (!condition) throw new Error(`复核未通过：${message}`);
}

export function validateReview(book, original, audit) {
  const {order, blind, rows} = audit;
  requireEvidence(book.sha256 === original.sha256 &&
    same(Object.keys(book.pages), Object.keys(original.pages)), '谱本或页集不符');
  requireEvidence(Array.isArray(order) && Array.isArray(blind) && blind.length === order.length &&
    new Set(order).size === order.length && order.length > 0 && Object.keys(rows).length === order.length,
    '盲读或裁决数量异常');
  const answers = new Map(order.map((id,i) => [id,blind[i]]));
  const seen = new Set();
  for (const [n,page] of Object.entries(book.pages)) {
    const prior = original.pages[n];
    requireEvidence(page.sha256 === prior.sha256 && page.source === prior.source &&
      same(page.deskew,prior.deskew) &&
      same(page.imageSize,prior.imageSize) && page.regions.length === prior.regions.length,
      `第 ${n} 页图像或框数变化，须重新制卷`);
    for (const [i,r] of page.regions.entries()) {
      const prev = prior.regions[i];
      const k = r.id;
      requireEvidence(prev.id === k && prev.kind === r.kind && prev.column === r.column &&
        same(prev.box,r.box) && !seen.has(k), `${k} 框号、栏位或边界变化`);
      seen.add(k);
      if (r.kind !== '谱字') {
        requireEvidence(same(r,prev), `${k} 不属于本次谱字复核`);
        continue;
      }
      const d = rows[k];
      const answer = answers.get(k);
      requireEvidence(d && typeof answer === 'string' && answer.trim() && d.first === prev.candidate &&
        d.reading === r.candidate && /^[\p{Script=Han}〇]+$/u.test(d.reading), `${k} 缺盲读或原读、结论不符`);
      answers.delete(k);
      const reusedReviewed = !d.ruled && prev.auditStatus === '保留' && !/未逐框二读|初读/.test(d.reason);
      requireEvidence(typeof d.reason === 'string' && d.reason.trim().length >= 5 &&
        (d.reason !== prev.basis || reusedReviewed) && !/^(同上|沿用原读|待补|已复核)/.test(d.reason) &&
        typeof d.field === 'string' && d.field.trim(), `${k} 缺字段或独立笔画依据`);
      requireEvidence(Array.isArray(d.refs) && new Set(d.refs).size >= 2 &&
        d.refs.every(id => typeof id === 'string' && id.trim() && id !== k),
        `${k} 缺正反例`);
      requireEvidence(d.status === '待核' || d.status === (d.first === d.reading ? '保留' : '改判'),
        `${k} 裁决状态不符`);
      if (d.reading !== d.first) {
        const prevTag = audit.addedPages ? 'previous' : `previousV${audit.base.split('-v')[1]}`;
        requireEvidence(d.ruled === true && (r[prevTag] === d.first || r.previous === d.first),
          `${k} 改判缺专门裁决或旧读`);
      }
      const disagree = !prev.confirmedReading &&
        (answer !== d.first || d.comparison !== d.first || /[？?]/.test(answer) ||
          /[？?]/.test(d.comparison) || Boolean(prev.alternatives?.length));
      if (disagree) {
        requireEvidence(d.ruled === true, `${k} 存在分歧但未逐框裁决，禁止跳过`);
        for (const req of d.requiredChecks ?? []) {
          requireEvidence(d.checks && Object.hasOwn(d.checks, req), `${k} 缺少必填核验字段 ${req}`);
        }
      }
      if (!prev.confirmedReading && d.status !== '待核' && !d.ruled) {
        requireEvidence(answer === d.first && d.comparison === d.first && !prev.alternatives?.length,
          `${k} 分歧不可自动撤疑`);
      }
      const score = r.confidenceScore;
      requireEvidence(Number.isFinite(score) && score >= 0 && score <= 1 &&
        r.confidence === (score < 1/3 ? '低' : score < 2/3 ? '中' : '高') &&
        (score !== 1 || prev.confirmedReading), `${k} 分数或等级异常`);
      requireEvidence(r.confirmedReading === prev.confirmedReading &&
        (!prev.confirmedReading || same(r,prev)), `${k} 不得覆盖或新增手校`);
    }
  }
  requireEvidence(!answers.size, '存在多余盲读');
}

export function validateRecut(book, original, numbers, base) {
  const replaced = new Set(numbers.map(String));
  requireEvidence(replaced.size && replaced.size === numbers.length &&
    same(Object.keys(book.pages),Object.keys(original.pages)) && book.sha256 === original.sha256 &&
    book.start === original.start && book.pageCount === original.pageCount &&
    book.coordinates === original.coordinates, '重框范围或谱本不符');
  for (const [n,prev] of Object.entries(original.pages)) {
    const page = book.pages[n];
    if (!replaced.has(n)) {
      requireEvidence(same(page,prev), `历史页 ${n} 已变化`);
      continue;
    }
    replaced.delete(n);
    requireEvidence(page.recutFrom === base && !page.reviewed && !page.glyphsReviewed &&
      page.sha256 === prev.sha256 && page.source === prev.source && same(page.deskew,prev.deskew) &&
      same(page.imageSize,prev.imageSize) && !prev.regions.some(r=>r.confirmedReading || r.reviewed),
      `第 ${n} 页只能替换未手校框，新框不得声称已复核`);
    const ids = new Set(prev.regions.map(r=>r.id));
    const [w,h] = page.imageSize;
    requireEvidence(page.regions.some(r=>r.kind==='谱字'), `第 ${n} 页缺谱字`);
    for (const r of page.regions) {
      const [x,y,u,v] = r.box;
      requireEvidence(!ids.has(r.id) && r.id.startsWith(`p${n.padStart(3,'0')}-`) &&
        r.addedIn === Number(base.split('-v')[1])+1 && !r.confirmedReading && !r.auditStatus &&
        !r.reviewed && r.candidate.trim() && Number.isFinite(r.confidenceScore) &&
        r.confidenceScore >= 0 && r.confidenceScore < 2/3 &&
        r.confidence === (r.confidenceScore < 1/3 ? '低' : '中') &&
        0<=x && x<u && u<=w && 0<=y && y<v && v<=h, `${r.id} 重框编号、坐标或状态异常`);
      ids.add(r.id);
    }
  }
  requireEvidence(!replaced.size,'重框页不存在');
}

export function validateSelective(book, original, audit) {
  const {blind, rows, confirmations, controls, focus, page:n} = audit;
  const page = book.pages[n], prior = original.pages[n];
  const {pages, review, ...metadata} = book;
  const {pages:oldPages, review:oldReview, ...oldMetadata} = original;
  requireEvidence(same(metadata,oldMetadata) && same(Object.keys(pages),Object.keys(oldPages)) &&
    prior && page.selectiveReview === true && same({...page,regions:[]},{...prior,regions:[],selectiveReview:true}),
    '定向复核范围或页面元数据不符');
  for (const key of Object.keys(pages)) {
    if (key !== String(n)) requireEvidence(same(pages[key],oldPages[key]), `非目标页 ${key} 发生变化`);
  }
  const glyphs = prior.regions.filter(r=>r.kind==='谱字');
  requireEvidence(glyphs.length && Object.keys(blind).length === glyphs.length &&
    page.regions.length === prior.regions.length, '盲读或框数缺失');
  const required = new Set(focus);
  for (const r of glyphs) {
    const b = blind[r.id];
    requireEvidence(typeof b === 'string' && b.trim(), `${r.id} 缺盲读`);
    if (b !== r.candidate || /待辨|未辨|[？?]/.test(b) || r.uncertain || r.alternatives?.length ||
        r.classifierAlerts?.length || r.auditStatus === '待核') required.add(r.id);
  }
  requireEvidence(controls.length === Math.min(5,glyphs.length-required.size) &&
    new Set(controls).size === controls.length && controls.every(k=>!required.has(k)), '一致项抽查不足');
  const selected = new Set([...required,...controls]);
  requireEvidence(selected.size === Object.keys(rows).length &&
    audit.order?.length === selected.size && new Set(audit.order).size === selected.size &&
    audit.order.every(k=>selected.has(k)) &&
    [...selected].every(k=>Object.hasOwn(blind,k) && Object.hasOwn(rows,k)) &&
    Object.keys(confirmations).every(k=>selected.has(k)), '定向复核漏项或越界');
  for (const [i,r] of page.regions.entries()) {
    const old = prior.regions[i], k = old.id;
    if (!selected.has(k) || old.confirmedReading) {
      requireEvidence(same(old,r),`${k} 未送审或手校框被改写`);
      if (!selected.has(k)) continue;
    }
    const task = rows[k], d = task.decision;
    requireEvidence(task.first === old.candidate && task.blind === blind[k] &&
      Object.values(task.refs).some(refs=>refs.length) &&
      task.comparison?.trim() && d?.reason?.trim().length >= 5 && d.reading === r.candidate &&
      old.id === r.id && old.column === r.column && same(old.box,r.box) && old.kind === r.kind,
      `${k} 对照、裁决或框不符`);
    if (old.confirmedReading) continue;
    requireEvidence(r.basis === d.reason && r.blind === blind[k] && r.comparisonReading === task.comparison &&
      task.requiredChecks.every(field=>Object.hasOwn(d.checks,field)), `${k} 证据缺失`);
    if (old.candidate !== r.candidate) {
      requireEvidence(r[`previousV${audit.base.split('-v')[1]}`] === old.candidate, `${k} 缺旧读`);
    }
    if (Object.hasOwn(confirmations,k)) {
      requireEvidence(confirmations[k] === r.candidate && r.confirmedReading === true &&
        r.confidenceScore === 1 && r.confidence === '高' && !r.uncertain && !r.alternatives?.length &&
        !r.classifierAlerts?.length, `${k} 明确校文不符`);
    } else {
      requireEvidence(!r.confirmedReading && Number.isFinite(r.confidenceScore) && r.confidenceScore < 1 &&
        (!old.classifierAlerts?.length || (r.candidate === old.candidate && r.auditStatus === '待核')),
        `${k} 未确认不得升为手校或覆盖分类器争议`);
    }
  }
}

export function validateConfirmation(book, original, audit) {
  const expected = structuredClone(original);
  expected.review = book.review;
  const page = expected.pages[audit.page];
  const entries = Object.entries(audit.confirmations);
  requireEvidence(page && entries.length, '缺少待核页或确认记录');
  for (const [id,{reading,reason}] of entries) {
    const r = page.regions.find(item=>item.id === id);
    requireEvidence(r?.kind === '谱字' && r.auditStatus === '待核' && !r.confirmedReading &&
      typeof reading === 'string' && /^[\p{Script=Han}〇]+$/u.test(reading) && !/待辨|未辨/.test(reading) &&
      typeof reason === 'string' && reason.trim().length >= 5, `${id} 不是有效的待核校文`);
    r.auditStatus = reading === r.candidate ? '保留' : '改判';
    if (reading !== r.candidate) {
      r[`previousV${audit.base.split('-v')[1]}`] = r.candidate;
      r.previous ??= r.candidate;
    }
    Object.assign(r,{candidate:reading,basis:reason,confidence:'高',confidenceScore:1,confirmedReading:true});
    for (const key of ['uncertain','classifierAlerts','alternatives']) delete r[key];
  }
  requireEvidence(isDeepStrictEqual(book,expected), '待核校文或其他框与确认清单不符');
}

function moveNoteModifiers(pages, audit) {
  const moved = new Set();
  for (const {page,first,cut,ids} of audit.moves ?? []) {
    const q = pages[page];
    const index = q.regions.findIndex(r => r.id === first);
    const a = q.regions[index], b = q.regions[index+1];
    requireEvidence(a && b && a.group && a.group === b.group && a.column === b.column &&
      [a,b].every(r => r.kind === '小字' && !r.parts && !r.confirmedReading && !r.reviewed && !moved.has(r.id)) &&
      Number.isInteger(cut) && a.box[1] < cut && cut < a.box[3] &&
      ids.length === 2 && ids[0] !== ids[1] && ids.every(id => id.startsWith(first.split('-')[0] + '-') &&
        /^p\d{3}-[1-9]\d*$/.test(id) && !q.regions.some(r => r.id === id) &&
        !q.retiredFrames?.[id] && Object.hasOwn(audit.rows,id)), `${first} 夹注切点或框号无效`);
    q.retiredFrames ??= {};
    for (const [i,r] of [a,b].entries()) {
      for (const entry of Object.values(q.retiredFrames)) {
        if (entry.mergedInto === r.id) entry.mergedInto = ids[i];
      }
      q.retiredFrames[r.id] = {original:structuredClone(r),mergedInto:ids[i]};
      r.id = ids[i];
      r.addedIn = Number(audit.base.split('-v')[1])+1;
      moved.add(r.id);
    }
    for (const r of q.regions) if (r.group === first) r.group = ids[0];
    const [x,,u,v] = a.box;
    a.box[3] = cut;
    b.parts = [[x,cut,u,v],b.box];
    b.box = bounds(b.parts);
    if (a.uncertain) b.uncertain = true;
  }
  return moved;
}

export function validateNotes(book, original, audit, atlas = []) {
  const expected = structuredClone(original);
  expected.review = book.review;
  const moved = audit.version === 'guqin.print-review/1' ? moveNoteModifiers(expected.pages,audit) : new Set();
  const pending = new Set(Object.keys(audit.rows));
  requireEvidence(pending.size > 0, '缺小字校读清单');
  for (const [n,page] of Object.entries(expected.pages)) {
    for (const [i,r] of page.regions.entries()) {
      if (!pending.delete(r.id)) continue;
      const {original:old,reading,reason,sourcePage,refs,mode} = audit.rows[r.id];
      const printed = audit.version === 'guqin.print-review/1';
      if (printed) {
        const plates = refs.map(id => atlas.find(item => item.id === id));
        requireEvidence(plates.length && plates.every(Boolean) &&
          refs[0].startsWith(`${sourcePage}-`) &&
          (mode === 'direct' ? plates[0].label === reading && plates[0].kind === r.kind :
            mode === 'analogy' && r.kind === '小字' && new Set(refs).size >= 2),
          `${r.id} 指法原例或类推依据不符`);
      }
      requireEvidence((r.kind === '小字' || (printed && r.kind === '谱字' && !r.classifierAlerts?.length)) &&
        !r.confirmedReading && !r.reviewed &&
        old === r.candidate && (reading !== old || moved.has(r.id)) && typeof reading === 'string' &&
        /^[\p{Script=Han}〇]+$/u.test(reading) && Number.isInteger(sourcePage) && sourcePage > 0 &&
        typeof reason === 'string' && reason.trim().length >= 5, `${r.id} 原读、校文或依据不符`);
      if (printed && audit.rows[r.id].pending === true) r.uncertain = true;
      const {confidence,confidenceScore:score} = book.pages[n].regions[i];
      requireEvidence(Number.isFinite(score) && score >= 0 && score < 2/3 &&
        confidence === (score < 1/3 ? '低' : '中') && (!r.uncertain || confidence === '低'),
        `${r.id} 分数或疑标异常`);
      r[`previousV${audit.base.split('-v')[1]}`] = old;
      r.previous ??= old;
      Object.assign(r,{candidate:reading,basis:reason,auditStatus:reading === old ? '重框' : '改判',confidence,confidenceScore:score});
    }
  }
  requireEvidence(!pending.size && isDeepStrictEqual(book,expected), '校读清单漏项或存在其他改动');
}

function bounds(boxes) {
  return [0,1,2,3].map(i => (i < 2 ? Math.min : Math.max)(...boxes.map(box => box[i])));
}

export function validateActions(book, original, audit) {
  const expected = structuredClone(original);
  expected.review = book.review;
  const version = Number(audit.base.split('-v')[1]) + 1;
  const used = new Set();
  const ids = new Set(Object.values(original.pages).flatMap(p =>
    [...p.regions.map(r => r.id), ...Object.keys(p.retiredFrames ?? {})]));
  requireEvidence(audit.groups.length, '缺动作分框记录');
  for (const {page,order,outputs,cuts = {}} of audit.groups) {
    const target = expected.pages[page];
    const indices = order.map(id => target.regions.findIndex(r => r.id === id));
    const start = Math.min(...indices);
    requireEvidence(order.length && outputs.length && start >= 0 &&
      new Set(order).size === order.length && Math.max(...indices) === start + order.length - 1,
      `第 ${page} 页小字不连续或重复`);
    const source = indices.map(i => target.regions[i]);
    const column = source[0].column;
    for (const r of source) {
      requireEvidence(!used.has(r.id) && r.kind === '小字' && r.column === column &&
        !r.confirmedReading && !r.reviewed && !r.parts, `${r.id} 不可重框`);
      used.add(r.id);
    }
    const result = outputs.map(id => book.pages[page].regions.find(r => r.id === id));
    requireEvidence(result.every(Boolean) && source.map(r => r.candidate).join('') ===
      result.map(r => r.candidate).join(''), `第 ${page} 页动作重框不得改读`);
    const pending = new Set(Object.keys(cuts));
    let i = 0, offset = 0;
    for (const r of result) {
      if (!offset && r.id === source[i]?.id) {
        requireEvidence(isDeepStrictEqual(r,source[i++]), `${r.id} 原框被修改`);
        continue;
      }
      requireEvidence(!ids.has(r.id) && new RegExp(`^p${String(page).padStart(3,'0')}-[1-9]\\d*$`).test(r.id) &&
        r.kind === '小字' && r.column === column && r.addedIn === version &&
        r.candidate && r.basis && r.confidence === '低' && Number.isFinite(r.confidenceScore) &&
        r.confidenceScore >= 0 && r.confidenceScore < 1/3 &&
        Object.keys(r).every(k => ['id','kind','column','box','parts','candidate','addedIn','confidence',
          'confidenceScore','basis','uncertain'].includes(k)), `${r.id} 新框身份或状态异常`);
      ids.add(r.id);
      used.add(r.id);
      const parts = [];
      let remaining = r.candidate.length;
      while (remaining) {
        const old = source[i];
        const [x,y,u,v] = old.box;
        const size = Math.min(remaining,old.candidate.length-offset);
        const split = offset+size < old.candidate.length;
        if (split) requireEvidence(!offset && pending.delete(old.id) && Number.isInteger(cuts[old.id]) &&
          y < cuts[old.id] && cuts[old.id] < v, `${old.id} 切点无效`);
        requireEvidence(!old.uncertain || r.uncertain, `${old.id} 疑标丢失`);
        const piece = [x,offset ? cuts[old.id] : y,u,split ? cuts[old.id] : v];
        const last = parts.at(-1);
        if (last && Math.abs(x-last[0]) < 30 && Math.abs(piece[1]-last[3]) < 28) {
          parts[parts.length-1] = bounds([last,piece]);
        } else parts.push(piece);
        target.retiredFrames ??= {};
        target.retiredFrames[old.id] ??= {original:old,mergedInto:r.id};
        remaining -= size;
        offset = split ? size : 0;
        if (!split) i++;
      }
      requireEvidence(same(bounds(parts),r.box) && same(parts.length > 1 ? parts : undefined,r.parts),
        `${r.id} 动作边界不符`);
    }
    requireEvidence(!pending.size && i === source.length, '未使用的切点或旧框');
    target.regions.splice(start,order.length,...result);
  }
  requireEvidence(isDeepStrictEqual(book,expected), '动作重框以外的数据变化');
}

export function validateNoteGroups(book, original, audit) {
  const expected = structuredClone(original);
  expected.review = book.review;
  requireEvidence(audit.groups.length, '缺夹注分组清单');
  for (const [first,last] of audit.groups) {
    const rows = expected.pages[Number(first.slice(1,4))]?.regions ?? [];
    const start = rows.findIndex(r => r.id === first);
    const end = rows.findIndex(r => r.id === last);
    requireEvidence(start >= 0 && end > start, `${first} 夹注范围无效`);
    for (const r of rows.slice(start,end+1)) {
      requireEvidence(r.kind === '小字' && r.column === rows[start].column && !r.group,
        `${r.id} 夹注跨栏、重复或包含非小字`);
      r.group = first;
    }
  }
  requireEvidence(isDeepStrictEqual(book,expected), '夹注分组以外的数据变化');
}

export function checkBook(edition, baseline, book) {
  const config = json(`data/knowledge/books/${edition}.json`);
  requireEvidence(config.baseline === baseline && config.sha256 === book.sha256, `${edition} 档案与首页不一致`);
  const verified = new Set();
  function verifyImage(page) {
    if (verified.has(page)) return;
    const expected = config.publicImages ? config.publicImages[page.sha256] : page.sha256;
    requireEvidence(expected && digest(read(`web/${edition}/${page.source}`)) === expected,
      `网页图与原图映射不符：${page.source}`);
    verified.add(page);
  }
  if (config.publicImages) Object.values(book.pages).forEach(verifyImage);
  if (!config.review && !book.review && !config.requireReview) {
    const previous = `${edition}-v${Number(baseline.split('-v')[1])-1}`;
    if (previous !== `${edition}-v0`) {
      requireEvidence(!json(`data/baselines/${previous}.json`).review, '不可移除已启用的谱字门禁');
    }
    requireEvidence(!Object.values(book.pages).some(p=>p.reviewed || p.glyphsReviewed), '无记录不能标记已复读');
    return;
  }
  const path = `data/audits/${baseline}.json`;
  const audit = json(path);
  requireEvidence(config.review === digest(read(path)) && book.review === config.review,
    '复核证据摘要不符');
  requireEvidence(audit.base === `${edition}-v${Number(baseline.split('-v')[1])-1}`, '复核来源版本错误');
  const base = read(`data/baselines/${audit.base}.json`);
  if (['guqin.note-review/1','guqin.note-actions/1','guqin.note-groups/1','guqin.print-review/1'].includes(audit.version)) {
    requireEvidence(digest(base) === audit.baseHash &&
      digest(read(`data/baselines/${baseline}.json`)) === config.baselineHash, '小字校读基线摘要不符');
    const prior = JSON.parse(base);
    requireEvidence(digest(read(`data/audits/${audit.base}.json`)) === prior.review, '前版审计摘要不符');
    if (audit.version === 'guqin.print-review/1') {
      const prefix = `data/knowledge/books/${edition}-atlas`;
      const atlas = json(`${prefix}.json`);
      requireEvidence(config.atlasHash === audit.atlasHash && digest(read(`${prefix}.json`)) === audit.atlasHash &&
        digest(read(`${prefix}.webp`)) === atlas.sha256, '指法图例摘要不符');
      validateNotes(book,prior,audit,atlas.items);
      console.log(`${baseline}：原书图例校读 ${Object.keys(audit.rows).length} 框，非手校`);
      return;
    }
    if (audit.version === 'guqin.note-groups/1') {
      validateNoteGroups(book,prior,audit);
      console.log(`${baseline}：夹注 ${audit.groups.length} 组，原框、读序和校文不变`);
      return;
    }
    if (audit.version === 'guqin.note-actions/1') {
      validateActions(book,prior,audit);
      console.log(`${baseline}：小字动作重框 ${audit.groups.length} 组，非手校`);
      return;
    }
    validateNotes(book,prior,audit);
    console.log(`${baseline}：小字改读 ${Object.keys(audit.rows).length} 框，非手校`);
    return;
  }
  if (audit.version === 'guqin.pending-confirmation/1') {
    requireEvidence(digest(base) === audit.baseHash &&
      digest(read(`data/baselines/${baseline}.json`)) === config.baselineHash, '确认基线摘要不符');
    const prior = JSON.parse(base);
    requireEvidence(digest(read(`data/audits/${audit.base}.json`)) === prior.review, '前版审计摘要不符');
    validateConfirmation(book,prior,audit);
    const p = book.pages[audit.page];
    verifyImage(p);
    console.log(`${baseline}：第 ${audit.page} 页补充确认 ${Object.keys(audit.confirmations).length} 框`);
    return;
  }
  if (audit.version === 'guqin.selective/1') {
    requireEvidence(digest(base) === audit.baseHash &&
      digest(read(`data/baselines/${baseline}.json`)) === config.baselineHash, '定向复核基线摘要不符');
    validateSelective(book,JSON.parse(base),audit);
    const p = book.pages[audit.page];
    verifyImage(p);
    console.log(`${baseline}：第 ${audit.page} 页盲读 ${Object.keys(audit.blind).length}，定向复核 ${Object.keys(audit.rows).length}，明确确认 ${Object.keys(audit.confirmations).length}`);
    return;
  }
  if (audit.version === 'guqin.recut-draft/1') {
    requireEvidence(digest(base) === audit.baseHash &&
      digest(read(`data/baselines/${baseline}.json`)) === config.baselineHash, '重框基线摘要不符');
    validateRecut(book, JSON.parse(base), audit.pages, audit.base);
    for (const n of audit.pages) {
      const page = book.pages[n];
      requireEvidence(page.source === `p${String(n).padStart(3,'0')}.webp`, `第 ${n} 页图像名不符`);
      verifyImage(page);
    }
    console.log(`${baseline}：重框初稿 ${audit.pages.join('、')}，未标为已复核`);
    return;
  }
  requireEvidence(audit.version === 'guqin.glyph-review/1', '未知复核格式');
  requireEvidence(digest(base) === audit.baseHash && digest(JSON.stringify(audit.blind)) === audit.blindHash,
    '基线或盲卷已变化');
  requireEvidence(digest(JSON.stringify(audit.order)) === audit.orderHash &&
    digest(read('data/jianzipu13k/glyphs.zip')) === audit.archiveHash &&
    digest(read('data/jianzipu13k/corrections.json')) === audit.correctionsHash,
    '盲卷顺序或图例来源已变化');
  const baseObj = JSON.parse(base);
  const targetBook = audit.addedPages
    ? {sha256: book.sha256, pages: Object.fromEntries(audit.addedPages.map(n => [String(n), book.pages[String(n)]]))}
    : book;
  if (audit.addedPages) {
    const addedSet = new Set(audit.addedPages.map(String));
    for (const [n, p] of Object.entries(baseObj.pages)) {
      requireEvidence(!addedSet.has(n) && same(book.pages[n], p), `第 ${n} 页历史已审数据被意外修改`);
    }
    requireEvidence(same(Object.keys(book.pages).sort(), [...Object.keys(baseObj.pages), ...addedSet].sort()),
      '新增页列表与基线页集不符');
    validateReview(targetBook, audit.addedBase, audit);
  } else {
    validateReview(book, baseObj, audit);
  }
  requireEvidence(digest(read(`data/baselines/${baseline}.json`)) === config.baselineHash,
    '交付基线与已校验版本不符');
  const blind = new Map(audit.order.map((id,i)=>[id,audit.blind[i]]));
  for (const [n,p] of Object.entries(targetBook.pages)) {
    requireEvidence(!p.reviewed && p.glyphsReviewed === true && p.source === `p${n.padStart(3,'0')}.webp`,
      `第 ${n} 页图像名或复核范围异常`);
    verifyImage(p);
    for (const r of p.regions.filter(r=>r.kind === '谱字')) {
      const d = audit.rows[r.id];
      requireEvidence(d.refs.every(ref=>d.shown.includes(ref) && audit.labels[ref]) &&
        d.blind === blind.get(r.id) &&
        d.comparison?.trim() && d.observation?.trim() &&
        (r.confirmedReading || (r.basis === d.reason && r.blind === blind.get(r.id) &&
          r.comparisonReading === d.comparison && same(r.contrasts,d.refs) && r.auditStatus === d.status &&
          r.auditField === d.field && (d.status !== '待核' || r.confidence === '低'))),
        `${r.id} 缺对应图例、对照读法或疑项未降档`);
    }
  }
  console.log(`${baseline}：${audit.order.length} 谱字通过覆盖和证据检查`);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const html = read('index.html').toString();
  const books = [...html.matchAll(/data-([a-z]+)="(\1-v\d+)"/g)];
  requireEvidence(books.length, '首页没有待检查的谱本');
  for (const [,edition,baseline] of books) {
    checkBook(edition,baseline,json(`data/baselines/${baseline}.json`));
  }
}
