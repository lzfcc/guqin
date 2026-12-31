const $ = id => document.getElementById(id);
const diffPrefix = `guqin.book.diff/1:${book.sha256}:`;
const key = diffPrefix + baseline;
const versionOf = name => Number(name.split('-v')[1]);
const currentVersion = versionOf(baseline);
const pageNumbers = Object.keys(book.pages).map(Number);
const rank = {'低': 0, '中': 1, '高': 2};
const edits = {};
let page, rows, selected, zoom = 1;
let writable = true;
const retiredEdits = [];
function legacyReading(frame, text) {
  if (text === frame.candidate) return text;
  if (frame.kind === '小字' && frame.continuous) return text.replaceAll('·','');
  return frame.kind === '谱字' && frame.continuous
    ? text.replace(/（承[^）]*）|承前|[「·？?\s]/gu, '') || (text ? '待辨' : '')
    : text;
}

try {
  const current = localStorage.getItem(key);
  let raw = current;
  // Only pre-continuous exports need their old transcription separators removed.
  let savedVersion = current === null ? 0 : currentVersion;
  for (let v = currentVersion - 1; raw === null && v >= 1; v--) {
    raw = localStorage.getItem(`${diffPrefix}${edition}-v${v}`);
    if (raw !== null) savedVersion = v;
  }
  const saved = JSON.parse(raw);
  const legacy = !saved ? JSON.parse(localStorage.getItem(`guqin.book/1:${book.sha256}`)) : null;
  for (const [number, {regions, retiredFrames = {}, recutFrom}] of Object.entries(book.pages)) {
    if (recutFrom && savedVersion <= versionOf(recutFrom)) {
      const prefix = `p${number.padStart(3,'0')}-`;
      const count = Object.keys(saved ?? legacy ?? {}).filter(id => id.startsWith(prefix)).length;
      if (count) retiredEdits.push(`第 ${number} 页已重框，${count} 条旧校订未迁移`);
      continue;
    }
    for (const [id, entry] of Object.entries(retiredFrames)) {
      const text = saved?.[id] ?? legacy?.[id]?.reading;
      if (typeof text === 'string' && text !== entry.original.candidate) {
        retiredEdits.push(entry.mergedInto ? `${id} 已并入 ${entry.mergedInto}` : `${id} 为空框`);
      }
    }
    for (const r of regions) {
      const text = saved?.[r.id] ?? legacy?.[r.id]?.reading;
      const reading = !isWzz && savedVersion < 15 && typeof text === 'string' ? legacyReading(r,text) : text;
      if (typeof reading === 'string' && reading !== r.candidate) edits[r.id] = reading;
    }
  }
} catch (e) {
  writable = false;
  $('save').textContent = `无法读取进度，请导出保存：${e.message}`;
}

const currentText = r => edits[r.id] ?? r.candidate;
// Recut pages have new storage IDs so old edits cannot attach to different glyphs.
const recutNumbers = new Map();
for (const entry of Object.values(book.pages)) {
  if (entry.recutFrom || (isWzz && entry.retiredFrames)) {
    entry.regions.forEach((r,i) => recutNumbers.set(r.id,i+1));
  }
}
const frameNumber = r => recutNumbers.get(r.id) ?? r.id.split('-')[1];
const unknown = text => !text.trim() || text.includes('待辨');
const referenceVersion = 'guqin.book.references/1';
const referenceKey = `${referenceVersion}:${book.sha256}:${baseline}`;
// A null mark means 待考; a confirmation is tied to the exact reading.
const marks = new Map();
const referenceKind = r => r.kind === '谱字' || r.kind === '小字';
const confirmable = r => referenceKind(r) && !unknown(currentText(r)) &&
  !/未辨|待考|[?？]/.test(currentText(r)) && (!r.confirmedReading || currentText(r) === r.candidate);
const confirmed = r => marks.get(r.id) === currentText(r);
try {
  if (!writable) throw new Error('校订进度不可用');
  // Recut frames get fresh IDs. Carry marks only for surviving IDs and matching readings.
  let rawMarks = localStorage.getItem(referenceKey);
  if (isWzz && currentVersion <= 18) {
    for (let v = currentVersion-1; rawMarks === null && v >= 14; v--) {
      rawMarks = localStorage.getItem(`${referenceVersion}:${book.sha256}:wzz-v${v}`);
    }
  }
  const saved = JSON.parse(rawMarks ?? '{}');
  if (!saved || typeof saved !== 'object' || Array.isArray(saved)) throw new Error('校例格式不符');
  for (const {regions} of Object.values(book.pages)) {
    for (const r of regions) {
      if (!referenceKind(r) || !Object.hasOwn(saved,r.id)) continue;
      if (saved[r.id] === null || (confirmable(r) && saved[r.id] === currentText(r))) {
        marks.set(r.id,saved[r.id]);
      }
    }
  }
} catch (e) {
  $('references').hidden = $('exportReferences').disabled = true;
  $('referenceError').textContent = `无法读取本机校例：${e.message}`;
}

function saveMarks() {
  try {
    localStorage.setItem(referenceKey, JSON.stringify(Object.fromEntries(marks)));
    $('referenceError').textContent = '';
  } catch (e) {
    $('referenceError').textContent = `校例保存失败，请导出快照（不含待考）：${e.message}`;
  }
}

function invalidateMarks(frames) {
  const before = marks.size;
  for (const r of frames) {
    if (typeof marks.get(r.id) === 'string' && !confirmed(r)) marks.delete(r.id);
  }
  if (marks.size !== before) saveMarks();
}

function referenceState(r) {
  if (!referenceKind(r)) return '仅谱字和小字可作校例';
  if (confirmed(r)) return '本机已确认';
  if (marks.get(r.id) === null) return '本机待考';
  if (r.confirmedReading && currentText(r) !== r.candidate) return '与手校冲突，请导出差异复核';
  return confirmable(r) ? '本机未确认' : '请先补全读法、去除疑标';
}

function updateReferences(r) {
  $('referenceState').textContent = `校例 · ${referenceState(r)}`;
  $('confirmFrame').disabled = !confirmable(r) || confirmed(r);
  $('deferFrame').disabled = !referenceKind(r) || marks.get(r.id) === null;
  $('undoFrame').disabled = !marks.has(r.id);
  $('confirmColumn').disabled = r.column == null;
}

function markFrames(scope) {
  const batch = scope === 'column' || scope === 'page';
  const targets = batch ? rows.filter(r => (scope === 'page' || r.column === selected.column) &&
    confirmable(r) && !marks.has(r.id)) : [selected];
  if (batch) {
    const range = `第 ${page} 页` + (scope === 'column' ? `第 ${selected.column} 栏` : '全页');
    if (!targets.length) {
      alert(`${range}没有可新增的校例。`);
      return;
    }
    if (!confirm(`确认${range}的 ${targets.length} 框为校例？\n包括筛选隐藏的谱字和小字，按当前读法确认。跳过已确认、待考、待辨、问号和空读法。`)) return;
  }
  for (const r of targets) {
    if (scope === 'undo') marks.delete(r.id);
    else marks.set(r.id, scope === 'defer' ? null : currentText(r));
  }
  saveMarks();
  renderList();
  choose(selected);
}
$('confirmFrame').onclick = () => markFrames('frame');
$('deferFrame').onclick = () => markFrames('defer');
$('undoFrame').onclick = () => markFrames('undo');
$('confirmColumn').onclick = () => markFrames('column');
$('confirmPage').onclick = () => markFrames('page');

function hasPreviousReading(r) {
  return r.previous && (!r.formatOnly || legacyReading(r, r.previous) !== r.candidate);
}

function matchesFilter(r) {
  const field = $('filter').value;
  const grade = $('only').value;
  if (grade && (grade === '中' ? r.confidence === '高' : r.confidence !== grade)) return false;
  if (field === 'previous') return r.added || hasPreviousReading(r);
  if (field === 'pendingReview') return r.auditStatus === '待核' || r.uncertain;
  if (field === 'thisReview') return r.auditStatus && r.auditStatus !== '重框' && r[`previousV${currentVersion-1}`] !== undefined;
  if (field === 'actions') return r.kind === '小字' && r.addedIn === 14;
  return !field || r[field]?.length;
}

function reveal(r) {
  if (matchesFilter(r)) return;
  $('only').value = '';
  if (!matchesFilter(r)) $('filter').value = '';
}

function visibleRows() {
  const result = rows.filter(matchesFilter);
  if ($('order').value === 'confidence') result.sort((a,b) =>
    rank[a.confidence] - rank[b.confidence] ||
    (a.confidenceScore ?? (rank[a.confidence] + .5) / 3) - (b.confidenceScore ?? (rank[b.confidence] + .5) / 3));
  return result;
}

function summary() {
  const changed = rows.filter(r => Object.hasOwn(edits,r.id)).length;
  const low = rows.filter(r => r.confidence === '低').length;
  const high = rows.filter(r => r.confidence === '高').length;
  $('summary').textContent = rows.length
    ? `本页 ${rows.length} 框 · 低 ${low} / 中 ${rows.length-low-high} / 高 ${high} · 已修改 ${changed}`
    : `第 ${page} 页 · ${book.pages[page]?.note ?? '待识别'}`;
  $('export').textContent = `导出差异 JSON（${Object.keys(edits).length}）`;
  $('exportReferences').textContent = `导出校例快照（${[...marks.values()].filter(text => text !== null).length}）`;
}

function confidence(r) {
  return r.confidence + (Number.isFinite(r.confidenceScore) ? ` ${r.confidenceScore.toFixed(3)}` : '');
}

function label(button, r) {
  const status = confirmed(r) ? '已确认 · ' : marks.get(r.id) === null ? '待考 · ' : '';
  button.querySelector('span').textContent = status + currentText(r);
  button.querySelector('b').textContent = `${Object.hasOwn(edits,r.id) ? '已改 · ' : ''}${r.alternatives?.length ? '备 · ' : ''}${confidence(r)}`;
}

function renderList() {
  summary();
  $('list').replaceChildren();
  for (const r of visibleRows()) {
    const button = document.createElement('button');
    button.dataset.id = r.id;
    button.classList.toggle('low', r.confidence === '低');
    const id = document.createElement('small');
    id.textContent = '#' + frameNumber(r);
    button.append(id, document.createElement('span'), document.createElement('b'));
    label(button,r);
    button.onclick = () => choose(r, true);
    $('list').append(button);
  }
  if (rows.length && !$('list').childElementCount) $('list').textContent = '本页没有符合筛选条件的框';
}

function crop(r, image = $('scan'), canvas = $('crop')) {
  const [w,h] = book.pages[Number(r.id.slice(1,4))].imageSize;
  const parts = r.parts ?? [r.box];
  canvas.width = Math.max(...parts.map(([x,,u]) => u-x));
  canvas.height = parts.reduce((sum,[,y,,v]) => sum+v-y,0);
  if (!image.complete || !image.naturalWidth) return;
  const sx = image.naturalWidth/w, sy = image.naturalHeight/h;
  let top = 0;
  for (const [x,y,u,v] of parts) {
    canvas.getContext('2d').drawImage(image, x*sx, y*sy, (u-x)*sx, (v-y)*sy,
      Math.floor((canvas.width-(u-x))/2), top, u-x, v-y);
    top += v-y;
  }
}

function showNoteContext(r) {
  const context = $('noteContext');
  context.replaceChildren();
  context.hidden = !r?.group;
  $('groupOutline')?.remove();
  if (!r?.group) return;
  const group = rows.filter(row => row.group === r.group);
  context.append('整组夹注：');
  for (const row of group) {
    const text = currentText(row) || '〔未填〕';
    if (row !== r) context.append(text);
    else {
      const active = document.createElement('strong');
      active.textContent = text;
      context.append(active);
    }
  }
  const [w,h] = book.pages[page].imageSize;
  const left = Math.min(...group.map(row => row.box[0]));
  const top = Math.min(...group.map(row => row.box[1]));
  const right = Math.max(...group.map(row => row.box[2]));
  const bottom = Math.max(...group.map(row => row.box[3]));
  const outline = document.createElement('div');
  outline.id = 'groupOutline';
  Object.assign(outline.style, {left:`${100*left/w}%`, top:`${100*top/h}%`,
    width:`${100*(right-left)/w}%`, height:`${100*(bottom-top)/h}%`});
  $('layer').prepend(outline);
}

const catalog = scoreCatalog(edition,book.pages);
const pieceMenu = $('piece'), sectionMenu = $('section');
pieceMenu.add(new Option('选择曲目',''));
pieceMenu.options[0].disabled = true;
let volumeGroup;
for (const piece of catalog.pieces) {
  if (volumeGroup?.label !== piece.volume) {
    volumeGroup = document.createElement('optgroup');
    volumeGroup.label = piece.volume;
    pieceMenu.append(volumeGroup);
  }
  volumeGroup.append(new Option(`${piece.title} · 第 ${piece.page} 页起`,piece.id));
}
let activePiece;
function syncCatalog(r) {
  const {piece,section} = catalog.locations.get(r?.id ?? rows[0]?.id) ?? {};
  pieceMenu.value = piece?.id ?? '';
  if (activePiece !== piece || !sectionMenu.length) {
    activePiece = piece;
    sectionMenu.replaceChildren(new Option(piece ? '曲首' : '选择段落',''));
    for (const part of piece?.sections ?? []) {
      sectionMenu.add(new Option(`${part.title} · 第 ${part.page} 页起`,part.id));
    }
    sectionMenu.disabled = !piece;
  }
  sectionMenu.value = section?.id ?? '';
}
pieceMenu.onchange = sectionMenu.onchange = event => {
  const id = event.target.value || activePiece.id;
  if (location.hash === `#${id}`) navigate();
  else location.hash = id;
};

function choose(r, locate = false) {
  selected = r;
  syncCatalog(r);
  showNoteContext(r);
  const hash = r ? `#${r.id}` : `#page-${page}`;
  if (!navigating && location.hash !== hash) history.replaceState(null, '', hash);
  $('detail').hidden = !r;
  for (const button of document.querySelectorAll('[data-id]')) {
    const active = button.dataset.id === r?.id;
    button.setAttribute('aria-pressed', String(active));
    button.classList.toggle('edited', Object.hasOwn(edits,button.dataset.id));
    if (active && locate && button.parentElement === $('layer')) {
      const view = $('viewport');
      view.scrollTo(button.offsetLeft + (button.offsetWidth-view.clientWidth)/2,
                    button.offsetTop + (button.offsetHeight-view.clientHeight)/2);
    }
  }
  if (!r) return;
  updateReferences(r);
  $('related').hidden = !notesByFrame.has(r.id);
  $('similar').hidden = $('same').hidden = r.kind !== '谱字';
  $('meta').textContent = `${position(r)} · 第 ${r.column} 栏 · ${r.kind} · 基线置信度 ${confidence(r)}`;
  $('meta').title = r.id;
  $('reset').disabled = !Object.hasOwn(edits,r.id);
  const reading = currentText(r);
  if ($('reading').value !== reading) $('reading').value = reading;
  const alternatives = $('alternatives');
  alternatives.replaceChildren();
  alternatives.hidden = !r.alternatives?.length;
  if (!alternatives.hidden) {
    alternatives.append('备读');
    for (const text of r.alternatives) {
      const button = document.createElement('button');
      button.textContent = text;
      button.setAttribute('aria-label', `采用备读：${text}`);
      button.onclick = () => {
        $('reading').value = text;
        save();
      };
      alternatives.append(button);
    }
  }
  $('comparison').textContent = [
    r.added && '新增框',
    r.confirmedReading && '沿用手校',
    r.auditStatus && (r.kind === '小字' ? '小字校读 · 未经琴人确认' :
      `${r.auditStatus} · ${r.auditField}　盲读：${r.blind}　对照：${r.comparisonReading}`),
    r.contrasts?.length && `参考：${r.contrasts.join('、')}`,
    r.classifierAlerts?.length && `分类器提示：${r.classifierAlerts.join('、')}`,
    hasPreviousReading(r) && `初稿：${legacyReading(r,r.previous)}`,
    r.reference && `琴衡：${r.reference}`
  ].filter(Boolean).join('　');
  $('basis').textContent = `原读：${r.candidate}　${r.basis}`;
  crop(r);
  if (!locate) {
    const list = $('list');
    const item = list.querySelector('[aria-pressed=true]').getBoundingClientRect();
    const bounds = list.getBoundingClientRect();
    if (item.top < bounds.top || item.bottom > bounds.bottom) {
      list.scrollTop += (item.top + item.bottom - bounds.top - bounds.bottom) / 2;
    }
  }
}

function show(n) {
  page = n;
  $('page').value = n;
  $('prev').disabled = n === pageNumbers[0];
  $('next').disabled = n === pageNumbers.at(-1);
  $('viewport').scrollTo(0,0);
  $('error').textContent = retiredEdits.length ? `旧校订仍在旧版，需人工核对：${retiredEdits.join('、')}` : '';
  $('scan').alt = `${bookTitle} · PDF 第 ${n} 页`;
  const name = `p${String(n).padStart(3,'0')}`;
  $('scan').src = !isWzz && location.protocol === 'file:' ? `./output/sqmp/${name}.jpg` : `./web/${edition}/${name}.webp`;
  rows = book.pages[n]?.regions ?? [];
  $('tools').hidden = $('hint').hidden = $('toggle').disabled = !rows.length;
  $('layer').replaceChildren();
  for (const r of rows) for (const [x,y,x2,y2] of r.parts ?? [r.box]) {
    const [w,h] = book.pages[n].imageSize;
    const box = document.createElement('button');
    box.dataset.id = r.id;
    box.classList.toggle('low', r.confidence === '低');
    box.setAttribute('aria-label', `${position(r)} ${r.candidate} ${r.confidence}置信`);
    Object.assign(box.style, {left:`${100*x/w}%`, top:`${100*y/h}%`,
      width:`${100*(x2-x)/w}%`, height:`${100*(y2-y)/h}%`});
    box.onclick = () => {
      if (!matchesFilter(r)) {
        reveal(r);
        renderList();
      }
      choose(r);
    };
    $('layer').append(box);
  }
  renderList();
  choose(visibleRows()[0], true);
}

function save() {
  const reading = $('reading').value;
  const changed = reading !== selected.candidate;
  if (changed) edits[selected.id] = reading;
  else delete edits[selected.id];
  invalidateMarks([selected]);
  updateReferences(selected);
  $('reset').disabled = !changed;
  showNoteContext(selected);
  for (const part of $('layer').querySelectorAll('[aria-pressed=true]')) part.classList.toggle('edited',changed);
  label($('list').querySelector('[aria-pressed=true]'), selected);
  summary();
  if (writable) {
    try {
      localStorage.setItem(key, JSON.stringify(edits));
      $('save').textContent = '已保存在本机';
    } catch (e) {
      $('save').textContent = `保存失败，请导出：${e.message}`;
    }
  }
}

function zoomTo(value) {
  zoom = Math.min(4, Math.max(1,value));
  $('paper').style.width = `${zoom*100}%`;
  $('fit').textContent = zoom === 1 ? '适宽' : `${zoom*100}%`;
  if (selected) choose(selected, true);
}

const notesByFrame = new Map();
for (const group of isWzz ? [] : $('notes').querySelectorAll('[data-frames]')) {
  for (const id of group.dataset.frames.split(/\s+/)) {
    const [prefix, number] = id.split('-');
    const n = Number(prefix.slice(1));
    const target = book.pages[n]?.regions.find(r => r.id === id);
    const link = document.createElement('button');
    link.textContent = `${n}-${number}`;
    link.setAttribute('aria-label', `查看第 ${n} 页第 ${number} 框`);
    link.disabled = !target;
    notesByFrame.set(id, group.closest('details'));
    link.onclick = () => {
      $('notes').close();
      reveal(target);
      if ($('layer').classList.contains('off')) $('toggle').click();
      show(n);
      choose(target, true);
      $('list').querySelector('[aria-pressed=true]').scrollIntoView({block:'nearest'});
    };
    group.append(link);
  }
}
$('openNotes').onclick = () => $('notes').showModal();
$('related').onclick = () => {
  const entry = notesByFrame.get(selected.id);
  entry.open = true;
  $('notes').showModal();
  $('notes').scrollTop = entry.offsetTop - $('notes').querySelector('form').offsetHeight;
};

if (book.review) {
  $('filter').add(new Option('本轮待核','pendingReview'));
  if (isWzz && currentVersion >= 14) {
    $('filter').add(new Option('V14 重框','actions'));
  }
  if (baseline !== 'wzz-v14' && baseline !== 'wzz-v15') $('filter').add(new Option('本轮改读','thisReview'));
  $('filter').add(new Option('分类器备读','classifierAlerts'));
}
for (const n of pageNumbers) {
  const entry = book.pages[n];
  const suffix = entry?.regions.length
    ? (entry.selectiveReview && book.review ? '定向复核' : entry.recutFrom ? '重框试读' :
      entry.reviewed ? '已二读' : entry.glyphsReviewed && book.review ? '谱字复核' : '初稿')
    : entry?.note;
  const number = isWzz ? `PDF 第 ${n} 页` : `第 ${n} / ${book.pageCount} 页`;
  $('page').add(new Option(`${number}${suffix ? ` · ${suffix}` : ''}`,n));
}
$('scan').onload = () => {
  if (!selected) return;
  crop(selected);
  const active = $('layer').querySelector('[aria-pressed=true]');
  if (active) active.scrollIntoView({block:'nearest',inline:'nearest'});
};
$('scan').onerror = () => {
  if (location.protocol === 'file:' && $('scan').src.endsWith('.jpg')) {
    $('scan').src = `./web/sqmp/p${String(page).padStart(3,'0')}.webp`;
    return;
  }
  $('error').textContent = `第 ${page} 页谱图加载失败，请检查网络或本地网页资源。`;
};
$('page').onchange = e => show(Number(e.target.value));
$('prev').onclick = () => show(page-1);
$('next').onclick = () => show(page+1);
$('zoomIn').onclick = () => zoomTo(zoom+.5);
$('zoomOut').onclick = () => zoomTo(zoom-.5);
$('fit').onclick = () => zoomTo(1);
$('toggle').onclick = () => {
  $('toggle').textContent = $('layer').classList.toggle('off') ? '显示框' : '隐藏框';
};
$('only').onchange = $('order').onchange = $('filter').onchange = () => {
  renderList();
  choose(visibleRows()[0], true);
};
$('reading').oninput = save;
$('reset').onclick = () => {
  $('reading').value = selected.candidate;
  save();
};
$('restore').disabled = !writable;
$('restore').onclick = () => $('backup').click();
$('backup').onchange = async () => {
  const file = $('backup').files[0];
  if (!file) return;
  $('backup').value = '';
  try {
    const data = JSON.parse(await file.text());
    if (data?.version !== 'guqin.book.diff/1' || data.sha256 !== book.sha256 ||
        typeof data.baseline !== 'string' || !data.baseline.startsWith(`${edition}-v`) ||
        !/^(sqmp|wzz)-v[1-9]\d*$/.test(data.baseline) ||
        versionOf(data.baseline) > currentVersion || !Array.isArray(data.changes)) {
      throw new Error('谱本、版本或差异格式不符');
    }
    const merged = {...edits};
    const seen = new Set();
    const imported = [];
    for (const {page: n, id, original, reading: text} of data.changes) {
      const retired = book.pages[n]?.retiredFrames?.[id];
      if (retired) {
        const detail = retired.mergedInto ? `已并入 ${retired.mergedInto}` : '为空框，已停用';
        throw new Error(`${id} ${detail}，请先核对旧校订，未导入任何改动`);
      }
      const frame = Number.isInteger(n) && book.pages[n]?.regions.find(r => r.id === id);
      const version = versionOf(data.baseline);
      let prior = frame?.candidate;
      for (let v = currentVersion - 1; v >= Math.max(isWzz ? 1 : 14, version); v--) {
        prior = frame?.[`previousV${v}`] ?? (book.pages[n]?.previousBaseline === `${edition}-v${v}` ? frame?.previous : null) ?? prior;
      }
      if (!isWzz && version < 14) prior = frame?.previous ?? frame?.candidate;
      if (!frame || seen.has(id) || typeof text !== 'string' || typeof original !== 'string' ||
          (frame?.addedIn && version < frame.addedIn) ||
          (!isWzz && version < 13 && n > 19) ||
          (data.baseline === baseline && original !== frame.candidate) ||
          (data.baseline !== baseline && (isWzz || version >= 12) && original !== prior)) {
        throw new Error(`框号或原读不符：${id}`);
      }
      const reading = !isWzz && version < 15 ? legacyReading(frame,text) : text;
      seen.add(id);
      if (Object.hasOwn(edits,id) && edits[id] !== reading) {
        throw new Error(`${id} 与本机校订冲突，未导入任何改动`);
      }
      if (reading !== frame.candidate && !Object.hasOwn(edits,id)) {
        merged[id] = reading;
        imported.push(frame);
      }
    }
    localStorage.setItem(key, JSON.stringify(merged));
    Object.assign(edits, merged);
    invalidateMarks(imported);
    renderList();
    choose(selected, true);
    $('save').textContent = `已恢复 ${imported.length} 条校订`;
  } catch (e) {
    $('save').textContent = `恢复失败：${e.message}`;
  }
};
$('export').onclick = () => {
  const changes = [];
  for (const [number,{regions}] of Object.entries(book.pages)) {
    for (const r of regions) {
      if (Object.hasOwn(edits,r.id)) {
        changes.push({page:Number(number), id:r.id, original:r.candidate, reading:edits[r.id]});
      }
    }
  }
  const data = {version:'guqin.book.diff/1', sha256:book.sha256, baseline, changes};
  download(data, `${edition}-review.json`);
};
$('exportReferences').onclick = () => {
  const entries = [];
  for (const [number,{regions}] of Object.entries(book.pages)) {
    for (const r of regions) {
      if (confirmed(r)) entries.push({page:Number(number), id:r.id, original:r.candidate, reading:currentText(r)});
    }
  }
  download({version:referenceVersion, sha256:book.sha256, baseline, entries}, `${edition}-references.json`);
};
function download(data, filename) {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([JSON.stringify(data,null,2)], {type:'application/json'}));
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
const glyphs = Object.values(book.pages).flatMap(p => p.regions.filter(r => r.kind === '谱字'));
const byId = new Map(glyphs.map(r => [r.id,r]));
const position = r => `${Number(r.id.slice(1,4))}-${frameNumber(r)}`;
let navigating = false;

function navigate() {
  const hash = location.hash.slice(1);
  $('lookup').close();
  if (!hash || hash === 'index') {
    navigating = hash === 'index';
    if (!page) show(book.start);
    navigating = false;
    if (hash === 'index') openIndex();
    return;
  }
  const match = /^(?:page-(\d+)|p(\d{3})-\d+)$/.exec(hash);
  const n = Number(match?.[1] ?? match?.[2]);
  const entry = book.pages[n];
  const retired = entry?.retiredFrames?.[hash];
  const target = entry?.regions.find(r => r.id === (retired?.mergedInto ?? hash));
  if (entry?.recutFrom && !target && match?.[2]) {
    show(n);
    $('error').textContent = `${hash} 已停用，第 ${n} 页已重新分框，请按原图重新定位。`;
    return;
  }
  if (!entry || (!target && !match[1])) {
    if (!page) show(book.start);
    $('error').textContent = retired ? `${hash} 已停用（空框）` : `找不到位置：${hash}`;
    return;
  }
  navigating = true;
  if (target) reveal(target);
  show(n);
  navigating = false;
  if (target) {
    if ($('layer').classList.contains('off')) $('toggle').click();
    choose(target, true);
    $('list').querySelector('[aria-pressed=true]').scrollIntoView({block:'nearest'});
    if (retired) $('error').textContent += ` ${hash} 已并入 ${target.id}`;
  }
}

let lookupRevision = 0;
function lookup(title, message, index = false) {
  lookupRevision++;
  $('lookupTitle').textContent = title;
  $('counts').textContent = message;
  $('catalog').hidden = !index;
  $('backIndex').hidden = index;
  $('results').replaceChildren();
  $('more').hidden = true;
  if (!$('lookup').open) $('lookup').showModal();
  $('lookup').scrollTop = 0;
}

function expansion(button, items, render, expanded = false) {
  button.hidden = items.length <= 12;
  function display() {
    button.textContent = expanded ? '只看前 12 个' : `显示全部（${items.length}）`;
    button.setAttribute('aria-expanded', String(expanded));
    render(expanded ? items : items.slice(0,12), expanded);
  }
  button.onclick = () => {
    expanded = !expanded;
    display();
  };
  display();
}

function card(r) {
  const link = document.createElement('a');
  link.href = `#${r.id}`;
  link.classList.toggle('origin', r === selected);
  link.onclick = e => {
    if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    $('lookup').close();
    if (location.hash === link.hash) navigate();
  };
  const canvas = document.createElement('canvas');
  const caption = document.createElement('small');
  caption.textContent = `${position(r)} · ${Object.hasOwn(edits,r.id) ? '已改' : r.confidence}`;
  link.append(canvas, currentText(r) || '未填', caption);
  const image = new Image();
  image.onload = () => crop(r, image, canvas);
  image.onerror = () => canvas.replaceWith('谱图加载失败');
  image.src = `./web/${edition}/${r.id.slice(0,4)}.webp`;
  return link;
}

function occurrences(text, rows) {
  lookup(text === null ? '待辨及未填' : `同读 · ${text}`,
    `${rows.length} 处 · ${new Set(rows.map(r => r.id.slice(0,4))).size} 页 · 按原谱顺序，点击回到原框`);
  expansion($('more'), rows, visible => {
    $('results').replaceChildren(...visible.map(card));
    $('lookup').scrollTop = 0;
  });
}

const fingers = ['大指','食指','中指','名指'];
const strokes = ['擘','托','抹','挑','勾','剔','打','摘'];
const compounds = ['掐撮','撮','掐拂历','拂滚','潑剌','抹挑','勾剔','打摘','打圆','双弹',
  '抹勾','抹历','抹剔','剔挑','连涓','涓','蠲','长锁','锁','轮','历','滚','拂','齐','全扶'];
const leftMethods = ['掐起','对起','对过','拶对','虛起','罨','掩','齪','按'];
const pendingLabel = '待辨及未填';
const categories = {
  method: [...strokes,...compounds,...leftMethods,'独立弦号','至','其他',pendingLabel],
  left: [...fingers,'跪','散音','就','撮类','未标明',pendingLabel],
  right: ['大指 · 擘托','食指 · 抹挑历拂','中指 · 勾剔','名指 · 打摘滚','复合及其他','未标明',pendingLabel],
  all: ['全部读法']
};

function indexCategory(text, mode) {
  if (mode === 'all') return '全部读法';
  if (text === null) return pendingLabel;
  const t = text.replace(/^「/, '').replaceAll('·','').replace(/[拨撥泼]剌/g,'潑剌')
    .replaceAll('過','过').replaceAll('虚起','虛起')
    .replaceAll('歷','历').replaceAll('滾','滚').replaceAll('對','对').replaceAll('輪','轮')
    .replaceAll('鎖','锁').replaceAll('長','长').replaceAll('連','连');
  if (mode === 'left') {
    if (t.includes('撮')) return '撮类';
    if (t.startsWith('散')) return '散音';
    if (/^[就跪]/.test(t)) return t[0];
    return fingers.find(f => f[0] === t[0]) ?? '未标明';
  }
  // Match the whole action before looking for a single stroke inside it.
  const compound = compounds.find(action => t.includes(action));
  const singles = [...t].filter(c => strokes.includes(c));
  if (mode === 'right') {
    if (compound === '历' || compound === '拂') return categories.right[1];
    if (compound === '滚') return categories.right[3];
    if (compound && !['抹挑','勾剔','打摘'].includes(compound)) return '复合及其他';
    if (!singles.length) return '未标明';
    const hand = c => Math.floor(strokes.indexOf(c)/2);
    const first = hand(singles[0]);
    return singles.every(c => hand(c) === first) ? categories.right[first] : '复合及其他';
  }
  if (compound) return compound;
  if (singles.length === 1) return singles[0];
  if (/^[一二三四五六七]+$/.test(t)) return '独立弦号';
  if (t.startsWith('至')) return '至';
  return leftMethods.find(action => t.includes(action)) ?? '其他';
}

function openIndex({expanded = new Set(), offset = 0} = {}) {
  const groups = new Map(), pending = [];
  for (const r of glyphs) {
    const text = currentText(r);
    if (unknown(text)) pending.push(r);
    else {
      if (!groups.has(text)) groups.set(text, []);
      groups.get(text).push(r);
    }
  }
  const entries = [...groups];
  if (pending.length) entries.push([null,pending]);
  lookup(isWzz ? '本批谱字索引' : '全书谱字索引', `谱字 ${glyphs.length} 框 · ${groups.size} 种当前读法 · 待辨及未填 ${pending.length} 框。含本机校订，不合并异写。`, true);
  const category = $('category');
  let sections;
  function render() {
    $('results').replaceChildren();
    const query = $('query').value.trim();
    for (const [name,items] of sections) {
      if (category.value && name !== category.value) continue;
      const matches = items.filter(([text]) => (text ?? pendingLabel).includes(query));
      if (!matches.length) continue;
      if ($('sortIndex').value === 'frequency') matches.sort((a,b) => b[1].length-a[1].length);
      const total = matches.reduce((sum,[,rows]) => sum+rows.length,0);
      const heading = document.createElement('h3');
      const count = document.createElement('small');
      count.textContent = `${total} 处`;
      const toggle = document.createElement('button');
      heading.append(name,count,' ',toggle);
      const section = document.createElement('div');
      section.style.display = 'contents';
      $('results').append(heading,section);
      expansion(toggle, matches, (visible, all) => {
        if (all) expanded.add(name);
        else expanded.delete(name);
        section.replaceChildren(...visible.map(([text,rows]) => {
          const button = document.createElement('button');
          button.textContent = `${text ?? pendingLabel} · ${rows.length}`;
          button.onclick = () => {
            const offset = $('lookup').scrollTop;
            occurrences(text, rows);
            $('backIndex').onclick = () => openIndex({expanded,offset});
          };
          return button;
        }));
      }, expanded.has(name));
    }
    if (!$('results').childElementCount) $('results').textContent = '没有匹配的读法';
    $('lookup').scrollTop = 0;
  }
  function regroup(selectedName) {
    const mode = $('groupBy').value;
    sections = new Map(categories[mode].map(name => [name,[]]));
    for (const entry of entries) sections.get(indexCategory(entry[0],mode)).push(entry);
    category.replaceChildren(new Option('全部分类',''));
    for (const [name,items] of sections) {
      if (items.length) category.add(new Option(`${name} · ${items.reduce((n,[,rs]) => n+rs.length,0)} 处`,name));
    }
    category.hidden = mode === 'all';
    category.value = sections.get(selectedName)?.length ? selectedName : '';
    render();
  }
  $('groupBy').onchange = () => regroup('');
  category.onchange = $('sortIndex').onchange = $('query').oninput = render;
  regroup(category.value);
  $('lookup').scrollTop = offset;
}
$('openIndex').onclick = () => { location.hash = 'index'; };
$('lookup').onclose = () => {
  if (!$('lookup').open && location.hash === '#index') {
    history.replaceState(null, '', selected ? `#${selected.id}` : `#page-${page}`);
  }
};
$('same').onclick = () => {
  $('backIndex').onclick = openIndex;
  const text = currentText(selected);
  occurrences(unknown(text) ? null : text, glyphs.filter(r =>
    unknown(text) ? unknown(currentText(r)) : currentText(r) === text));
};

let neighbors;
function loadNeighbors() {
  return new Promise((resolve,reject) => {
    const script = document.createElement('script');
    script.src = isWzz ? './web/wzz/neighbors.js' : './web/neighbors.js';
    script.onerror = () => reject(new Error('形近索引加载失败，请检查网页资源'));
    script.onload = () => {
      const data = window.bookNeighbors;
      const rows = data?.rows;
      if (data?.sha256 !== book.sha256 || !Array.isArray(rows) || rows.length !== glyphs.length ||
          new Set(rows.map(row => row[0])).size !== glyphs.length ||
          rows.some(([id,box,indices],i) => byId.get(id)?.box.join() !== box.join() ||
            indices.some(j => !rows[j] || j === i))) {
        reject(new Error('形近索引与现有字框不符，请重新运行 book_neighbors.py'));
        return;
      }
      resolve(new Map(rows.map(([id,,indices]) => [id,indices.map(i => byId.get(rows[i][0]))])));
    };
    document.body.append(script);
  });
}
$('similar').onclick = async () => {
  $('backIndex').onclick = openIndex;
  const r = selected;
  lookup(`形近 · ${position(r)}`, '正在加载字形索引…');
  const revision = lookupRevision;
  try {
    neighbors ??= loadNeighbors();
    const matches = (await neighbors).get(r.id);
    if (!$('lookup').open || revision !== lookupRevision) return;
    $('counts').textContent = `首格为原字，后 ${matches.length} 格按整字及上部图像相似度排序，不按读法筛选。`;
    $('results').replaceChildren(...[r,...matches].map(card));
  } catch (error) {
    neighbors = undefined;
    if (revision === lookupRevision) $('counts').textContent = error.message;
  }
};
window.addEventListener('hashchange', navigate);
navigate();
