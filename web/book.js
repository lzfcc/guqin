const $ = id => document.getElementById(id);
const key = `guqin.book.diff/1:${book.sha256}:${baseline}`;
const rank = {'低': 0, '中': 1, '高': 2};
const edits = {};
let page, rows, selected, zoom = 1;
let writable = true;
try {
  // All editions so far retain the IDs and coordinates of existing frames.
  const saved = JSON.parse(localStorage.getItem(key) ??
    localStorage.getItem(`guqin.book.diff/1:${book.sha256}:sqmp-v11`) ??
    localStorage.getItem(`guqin.book.diff/1:${book.sha256}:sqmp-v10`) ??
    localStorage.getItem(`guqin.book.diff/1:${book.sha256}:sqmp-v9`) ??
    localStorage.getItem(`guqin.book.diff/1:${book.sha256}:sqmp-v8`) ??
    localStorage.getItem(`guqin.book.diff/1:${book.sha256}:sqmp-v7`) ??
    localStorage.getItem(`guqin.book.diff/1:${book.sha256}:sqmp-v6`) ??
    localStorage.getItem(`guqin.book.diff/1:${book.sha256}:sqmp-v5`) ??
    localStorage.getItem(`guqin.book.diff/1:${book.sha256}:sqmp-v4`) ??
    localStorage.getItem(`guqin.book.diff/1:${book.sha256}:sqmp-v3`) ??
    localStorage.getItem(`guqin.book.diff/1:${book.sha256}:sqmp-v2`) ??
    localStorage.getItem(`guqin.book.diff/1:${book.sha256}:sqmp-v1`));
  const legacy = !saved ? JSON.parse(localStorage.getItem(`guqin.book/1:${book.sha256}`)) : null;
  for (const {regions} of Object.values(book.pages)) {
    for (const r of regions) {
      const reading = saved?.[r.id] ?? legacy?.[r.id]?.reading;
      if (typeof reading === 'string' && reading !== r.candidate) edits[r.id] = reading;
    }
  }
} catch (e) {
  writable = false;
  $('save').textContent = `无法读取进度，请导出保存：${e.message}`;
}

function visibleRows() {
  const result = rows.filter(r => !$('only').checked || r.confidence === '低');
  if ($('order').value === 'confidence') result.sort((a,b) => rank[a.confidence] - rank[b.confidence]);
  return result;
}

function summary() {
  const changed = rows.filter(r => Object.hasOwn(edits,r.id)).length;
  const low = rows.filter(r => r.confidence === '低').length;
  $('summary').textContent = rows.length
    ? `本页 ${rows.length} 框 · 低置信 ${low} · 已修改 ${changed}`
    : `第 ${page} 页 · 待识别`;
  $('export').textContent = `导出差异 JSON（${Object.keys(edits).length}）`;
}

function label(button, r) {
  button.querySelector('span').textContent = edits[r.id] ?? r.candidate;
  button.querySelector('b').textContent = `${Object.hasOwn(edits,r.id) ? '已改 · ' : ''}${r.confidence}`;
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
  if (rows.length && !$('list').childElementCount) $('list').textContent = '本页没有低置信项';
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
  $('meta').textContent = `第 ${r.column} 栏 · ${r.kind} · ${r.confidence}置信`;
  $('reset').disabled = !Object.hasOwn(edits,r.id);
  const reading = edits[r.id] ?? r.candidate;
  if ($('reading').value !== reading) $('reading').value = reading;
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
  $('error').textContent = '';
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
      if ($('only').checked && r.confidence !== '低') {
        $('only').checked = false;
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
      if ($('only').checked && target.confidence !== '低') $('only').checked = false;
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
  $('page').add(new Option(`第 ${n} / ${book.pageCount} 页${book.pages[n] ? ' · 有框' : ''}`,n));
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
$('only').onchange = $('order').onchange = () => {
  renderList();
  choose(visibleRows()[0], true);
};
$('reading').oninput = save;
$('reset').onclick = () => {
  $('reading').value = selected.candidate;
  save();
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
