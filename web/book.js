const $ = id => document.getElementById(id);
const diffPrefix = `guqin.book.diff/1:${book.sha256}:`;
const key = diffPrefix + baseline;
const rank = {'低': 0, '中': 1, '高': 2};
const edits = {};
let page, rows, selected, zoom = 1;
let writable = true;
const retiredEdits = [];
function legacyReading(frame, text) {
  if (frame.kind === '小字' && frame.continuous) return text.replaceAll('·','');
  return frame.kind === '谱字' && frame.continuous
    ? text.replace(/（承[^）]*）|承前|[「·？?\s]/gu, '') || (text ? '待辨' : '')
    : text;
}

try {
  const current = localStorage.getItem(key);
  let raw = current;
  for (let v = Number(baseline.slice(6)) - 1; raw === null && v >= 1; v--) {
    raw = localStorage.getItem(`${diffPrefix}sqmp-v${v}`);
  }
  const saved = JSON.parse(raw);
  const legacy = !saved ? JSON.parse(localStorage.getItem(`guqin.book/1:${book.sha256}`)) : null;
  for (const {regions, retiredFrames = {}} of Object.values(book.pages)) {
    for (const [id, entry] of Object.entries(retiredFrames)) {
      const text = saved?.[id] ?? legacy?.[id]?.reading;
      if (typeof text === 'string' && text !== entry.original.candidate) {
        retiredEdits.push(entry.mergedInto ? `${id} 已并入 ${entry.mergedInto}` : `${id} 为空框`);
      }
    }
    for (const r of regions) {
      const text = saved?.[r.id] ?? legacy?.[r.id]?.reading;
      const reading = current === null && typeof text === 'string' ? legacyReading(r,text) : text;
      if (typeof reading === 'string' && reading !== r.candidate) edits[r.id] = reading;
    }
  }
} catch (e) {
  writable = false;
  $('save').textContent = `无法读取进度，请导出保存：${e.message}`;
}

function hasPreviousReading(r) {
  return r.previous && (!r.formatOnly || legacyReading(r, r.previous) !== r.candidate);
}

function matchesFilter(r) {
  const field = $('filter').value;
  const grade = $('only').value;
  if (grade && (grade === '中' ? r.confidence === '高' : r.confidence !== grade)) return false;
  if (field === 'previous') return r.added || hasPreviousReading(r);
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
}

function confidence(r) {
  return r.confidence + (Number.isFinite(r.confidenceScore) ? ` ${r.confidenceScore.toFixed(3)}` : '');
}

function label(button, r) {
  button.querySelector('span').textContent = edits[r.id] ?? r.candidate;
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
    id.textContent = '#' + r.id.split('-').at(-1);
    button.append(id, document.createElement('span'), document.createElement('b'));
    label(button,r);
    button.onclick = () => choose(r, true);
    $('list').append(button);
  }
  if (rows.length && !$('list').childElementCount) $('list').textContent = '本页没有符合筛选条件的框';
}

function crop(r) {
  const [w,h] = book.pages[page].imageSize;
  const [x,y,x2,y2] = r.box;
  const image = $('scan'), canvas = $('crop');
  canvas.width = x2-x;
  canvas.height = y2-y;
  if (!image.complete || !image.naturalWidth) return;
  const sx = image.naturalWidth/w, sy = image.naturalHeight/h;
  canvas.getContext('2d').drawImage(image, x*sx, y*sy, canvas.width*sx, canvas.height*sy,
    0, 0, canvas.width, canvas.height);
}

function choose(r, locate = false) {
  selected = r;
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
  $('related').hidden = !notesByFrame.has(r.id);
  $('meta').textContent = `第 ${r.column} 栏 · ${r.kind} · 基线置信度 ${confidence(r)}`;
  $('reset').disabled = !Object.hasOwn(edits,r.id);
  const reading = edits[r.id] ?? r.candidate;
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
  $('prev').disabled = n === 1;
  $('next').disabled = n === book.pageCount;
  $('viewport').scrollTo(0,0);
  $('error').textContent = retiredEdits.length ? `旧校订仍在旧版，需人工核对：${retiredEdits.join('、')}` : '';
  $('scan').alt = `神奇秘谱 · PDF 第 ${n} 页`;
  const name = `p${String(n).padStart(3,'0')}`;
  $('scan').src = location.protocol === 'file:' ? `./output/sqmp/${name}.jpg` : `./web/sqmp/${name}.webp`;
  rows = book.pages[n]?.regions ?? [];
  $('tools').hidden = $('hint').hidden = $('toggle').disabled = !rows.length;
  $('layer').replaceChildren();
  for (const r of rows) {
    const [w,h] = book.pages[n].imageSize;
    const [x,y,x2,y2] = r.box;
    const box = document.createElement('button');
    box.dataset.id = r.id;
    box.classList.toggle('low', r.confidence === '低');
    box.setAttribute('aria-label', `${r.id} ${r.candidate} ${r.confidence}置信`);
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
  $('reset').disabled = !changed;
  $('layer').querySelector('[aria-pressed=true]').classList.toggle('edited',changed);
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
for (const group of $('notes').querySelectorAll('[data-frames]')) {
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

for (let n=1; n<=book.pageCount; n++) {
  const entry = book.pages[n];
  const suffix = entry?.regions.length ? (entry.reviewed ? '已二读' : '初稿') : entry?.note;
  $('page').add(new Option(`第 ${n} / ${book.pageCount} 页${suffix ? ` · ${suffix}` : ''}`,n));
}
$('scan').onload = () => { if (selected) crop(selected); };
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
        typeof data.baseline !== 'string' || !/^sqmp-v[1-9]\d*$/.test(data.baseline) ||
        Number(data.baseline.slice(6)) > Number(baseline.slice(6)) || !Array.isArray(data.changes)) {
      throw new Error('谱本、版本或差异格式不符');
    }
    const merged = {...edits};
    const seen = new Set();
    let count = 0;
    for (const {page: n, id, original, reading: text} of data.changes) {
      const retired = book.pages[n]?.retiredFrames?.[id];
      if (retired) {
        const detail = retired.mergedInto ? `已并入 ${retired.mergedInto}` : '为空框，已停用';
        throw new Error(`${id} ${detail}，请先核对旧校订，未导入任何改动`);
      }
      const frame = Number.isInteger(n) && book.pages[n]?.regions.find(r => r.id === id);
      const version = Number(data.baseline.slice(6));
      let prior = frame?.candidate;
      for (let v = Number(baseline.slice(6)) - 1; v >= Math.max(14, version); v--) {
        prior = frame?.[`previousV${v}`] ?? (book.pages[n]?.previousBaseline === `sqmp-v${v}` ? frame?.previous : null) ?? prior;
      }
      if (version < 14) prior = frame?.previous ?? frame?.candidate;
      if (!frame || seen.has(id) || typeof text !== 'string' || typeof original !== 'string' ||
          (frame?.addedIn && Number(data.baseline.slice(6)) < frame.addedIn) ||
          (Number(data.baseline.slice(6)) < 13 && n > 19) ||
          (data.baseline === baseline && original !== frame.candidate) ||
          (data.baseline !== baseline && Number(data.baseline.slice(6)) >= 12 && original !== prior)) {
        throw new Error(`框号或原读不符：${id}`);
      }
      const reading = data.baseline === baseline ? text : legacyReading(frame,text);
      seen.add(id);
      if (Object.hasOwn(edits,id) && edits[id] !== reading) {
        throw new Error(`${id} 与本机校订冲突，未导入任何改动`);
      }
      if (reading !== frame.candidate && !Object.hasOwn(edits,id)) {
        merged[id] = reading;
        count++;
      }
    }
    localStorage.setItem(key, JSON.stringify(merged));
    Object.assign(edits, merged);
    renderList();
    choose(selected, true);
    $('save').textContent = `已恢复 ${count} 条校订`;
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
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([JSON.stringify(data,null,2)], {type:'application/json'}));
  link.download = 'sqmp-review.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
};
show(book.start);
