'use strict';
const $ = id => document.getElementById(id);
const {pages, kinds, prefill='V1'} = sourceData;
$('edition').textContent = `${prefill} 预填`;
const version = 'guqin.pages.review/1';
const key = `${version}:${fingerprint}`;
const statuses = ['未校', '已校', '存疑'];
const blank = {reading:'', notes:'', status:'未校'};
let drafts = pages.map(page => ({
  seconds:0, edits:[], rows:page.regions.map(({id, column, kind, box}) =>
    ({id, column, kind, box, origins:[id], ...blank}))
}));
let current = 0, index = 0, zoom = 100, mode = '', start = null;
let lastActive = Date.now();
const draft = () => drafts[current];
const row = () => draft().rows[index];
const original = () => pages[current];
const undo = [];
const orderHint = $('order').textContent;

function restore(data) {
  if (data.version !== version || data.fingerprint !== fingerprint ||
      !Array.isArray(data.drafts) || data.drafts.length !== pages.length) {
    throw Error('文件不是本批次复校 JSON');
  }
  data.drafts.forEach(({rows, seconds, edits}, i) => {
    const [w,h] = pages[i].imageSize;
    const ids = new Set();
    const valid = new Set(pages[i].regions.map(r => r.id));
    if (!Array.isArray(rows) || !Number.isSafeInteger(seconds) || seconds < 0 ||
        !Array.isArray(edits) || edits.some(e => !['补框','删误框','拆框','合并','重画','调序'].includes(e.action))) {
      throw Error(`第 ${i+1} 页记录无效`);
    }
    for (const r of rows) {
      const [x,y,u,v] = r.box;
      if (!Array.isArray(r.box) || r.box.length !== 4 || !r.box.every(Number.isSafeInteger) ||
          x<0 || y<0 || u<=x || v<=y || u>w || v>h || typeof r.id !== 'string' || !r.id ||
          ids.has(r.id) || !Number.isSafeInteger(r.column) || r.column<1 || !kinds.includes(r.kind) ||
          !Array.isArray(r.origins) || r.origins.some(id => !valid.has(id)) ||
          !statuses.includes(r.status) || typeof r.reading !== 'string' ||
          (r.status==='已校' && !r.reading.trim()) || typeof r.notes !== 'string') {
        throw Error(`第 ${i+1} 页有无效框或校记`);
      }
      ids.add(r.id);
    }
  });
  drafts = data.drafts;
}

function save() {
  try {
    localStorage.setItem(key, JSON.stringify({version, fingerprint, drafts}));
    $('save').textContent = '草稿已存本机';
  } catch (error) {
    $('save').textContent = `无法保存草稿，请导出 JSON：${error.message}`;
  }
}

function stats() {
  const {rows, edits, seconds} = draft();
  const count = state => rows.filter(r => r.status===state).length;
  $('progress').textContent = `本页 ${rows.length} 框 · 已校 ${count('已校')} · 存疑 ${count('存疑')} · 未校 ${count('未校')}`;
  const revisions = rows.filter(r => r.status==='已校' && r.origins.length===1 &&
    original().regions.find(o => o.id===r.origins[0]).candidate !== r.reading.trim()).length;
  $('stats').textContent = ['补框','删误框','拆框','合并'].map(a =>
    `${a} ${edits.filter(e => e.action===a).length}`).join(' · ') +
    ` · 释读差异 ${revisions} · ${Math.floor(seconds/60)}分${seconds%60}秒`;
}

function position(element, [x,y,u,v]) {
  const [w,h] = original().imageSize;
  Object.assign(element.style, {left:`${100*x/w}%`, top:`${100*y/h}%`,
    width:`${100*(u-x)/w}%`, height:`${100*(v-y)/h}%`});
}

function drawCrop() {
  $('table').disabled = !$('scan').complete || !$('scan').naturalWidth;
  cropTo($('crop'), row());
}

function cropTo(canvas, r) {
  const image = $('scan');
  canvas.width = 1;
  if (!r || !image.complete || !image.naturalWidth) return;
  const [x,y,u,v] = r.box;
  canvas.width = u-x;
  canvas.height = v-y;
  canvas.getContext('2d').drawImage(image,x,y,u-x,v-y,0,0,u-x,v-y);
}

function tool(value) {
  mode = value;
  start = null;
  $('preview')?.remove();
  $('layer').classList.toggle('edit', !!mode);
  $('layer').hidden = !$('boxes').checked && !mode;
  for (const id of ['add','redraw','split','vertical']) $(id).classList.toggle('active',id===mode);
  $('instruction').textContent = !mode ? '点框选字' :
    (mode==='split' || mode==='vertical' ? '点框内分界线' : '在原图上拖出新框') + ' · Esc 取消';
}

function label(r, i) {
  return `${i+1} / ${draft().rows.length}　栏 ${r.column} · ${r.kind} · ${r.status}`;
}

function refresh() {
  stats();
  if (!row()) return;
  $('jump').options[index].text = label(row(), index);
  $('layer').children[index].className = 'current ' + ({已校:'done',存疑:'doubt'}[row().status] || '');
}

function render(scroll=true) {
  tool('');
  $('error').textContent = '';
  $('answers').hidden = true;
  $('order').textContent = orderHint;
  $('answers').textContent = '';
  $('reveal').textContent = '查看原判与旧评';
  const {rows} = draft();
  index = Math.max(0,Math.min(index,rows.length-1));
  const r = row();
  $('layer').replaceChildren();
  $('jump').replaceChildren();
  rows.forEach((item,i) => {
    const frame = document.createElement('i');
    frame.className = ({已校:'done',存疑:'doubt'}[item.status] || '');
    position(frame,item.box);
    frame.onclick = () => { if (!mode) select(i,false); };
    $('layer').append(frame);
    $('jump').add(new Option(label(item,i),i));
  });
  $('jump').selectedIndex = index;
  for (const field of ['column','kind','reading','notes','status']) $(field).value = r?.[field] ?? '';
  // Show a suggestion without recording it as a human reading before confirmation.
  if (r && !r.reading && !r.cleared && r.origins.length===1 && r.id===r.origins[0]) {
    $('reading').value = candidatesFor(r)[0];
  }
  for (const id of ['jump','column','kind','reading','notes','status','accept','remove','reveal','redraw','split','vertical']) {
    $(id).disabled = !r;
  }
  $('prev').disabled = $('up').disabled = !index;
  $('next').disabled = $('merge').disabled = $('down').disabled = index>=rows.length-1;
  $('undo').disabled = !undo.length;
  refresh();
  drawCrop();
  if (scroll && r) $('layer').children[index].scrollIntoView({block:'nearest',inline:'nearest'});
}

function select(i, scroll=true) {
  index = i;
  render(scroll);
}

function openPage(i) {
  current = i;
  $('page').selectedIndex = i;
  undo.length = 0;
  $('scan').src = images[i];
  $('viewport').scrollTo(0,0);
  select(0,false);
}

function snapshot() {
  undo.push({rows:structuredClone(draft().rows), index, length:draft().edits.length});
  if (undo.length>50) undo.shift();
  $('undo').disabled = false;
}

function change(action, before, after, target=index) {
  snapshot();
  draft().edits.push({action, index, before, after:after.map(r => r.id)});
  draft().rows.splice(index, before.length, ...after);
  save();
  select(target);
}

function edit(field) {
  const r = row();
  const value = field==='column' ? $('column').valueAsNumber : $(field).value;
  if (field==='column' && (!Number.isSafeInteger(value) || value<1)) {
    $('column').value = r.column;
    $('error').textContent = '栏号须为正整数';
    return;
  }
  if (field==='status' && value==='已校' && !$('reading').value.trim()) {
    $('status').value = r.status;
    $('error').textContent = '请先填写释读';
    return;
  }
  $('error').textContent = '';
  r[field] = value;
  if (field==='status' && value==='已校') r.reading = $('reading').value;
  if (field==='reading') r.cleared = !value;
  if (field==='reading' && !value.trim()) $('status').value = r.status = '未校';
  if (field==='reading' && !$('answers').hidden) showAnswers();
  refresh();
  save();
}

for (const field of ['column','kind','reading','notes','status']) {
  $(field).onfocus = snapshot;
  $(field)[['notes','reading'].includes(field) ? 'oninput' : 'onchange'] = () => edit(field);
}
$('undo').onclick = () => {
  const state = undo.pop();
  draft().rows = state.rows;
  draft().edits.length = state.length;
  save();
  select(state.index);
};
function candidatesFor(r) {
  return original().regions.filter(item => r.origins.includes(item.id)).map(item => item.candidate);
}
$('table').onclick = () => {
  $('title').textContent = `${original().source} · 试读候选（未校定）`;
  $('cards').replaceChildren();
  draft().rows.forEach((r,i) => {
    const card = document.createElement('button');
    const caption = document.createElement('small');
    caption.textContent = label(r,i);
    const canvas = document.createElement('canvas');
    cropTo(canvas,r);
    card.append(caption,canvas,candidatesFor(r).join(' / ') || '新增框');
    if (r.reading) card.append(document.createTextNode(`我的释读：${r.reading}`));
    card.onclick = () => { $('overview').close(); select(i); };
    $('cards').append(card);
  });
  $('overview').showModal();
  $('overview').scrollTop = 0;
};
$('close').onclick = () => $('overview').close();
$('overview').onclose = () => $('cards').replaceChildren();
$('reveal').onclick = () => {
  const panel = $('answers');
  panel.hidden = !panel.hidden;
  $('reveal').textContent = panel.hidden ? '查看原判与旧评' : '收起原判与旧评';
  if (!panel.hidden) showAnswers();
};
function showAnswers() {
  const panel = $('answers');
  const ids = row().origins;
  const candidates = candidatesFor(row());
  const previous = original().history.filter(h => h.matches.some(id => ids.includes(id)));
  panel.textContent = `试读：${candidates.join(' / ') || '新增框，无候选'}`;
  const shared = draft().rows.some(r => r!==row() && r.origins.some(id => ids.includes(id)));
  if (shared) {
    panel.textContent += '\n拆分前整框候选，勿直接当作子框释读。';
  }
  for (const h of previous) {
    panel.textContent += `\n旧框 ${h.id} · ${h.boundary}\n旧候选：${h.aiText}（${h.verdict}）` +
      (h.reading ? `\n旧释读：${h.reading}` : '') + (h.notes ? `\n校记：${h.notes}` : '');
  }
  if (candidates.length===1 && row().reading.trim()) {
    panel.textContent += row().reading.trim()===candidates[0] ? '\n与试读一致' : '\n与试读有差异';
  }
}
$('accept').onclick = () => {
  if (!$('reading').value.trim()) {
    $('error').textContent = '请填写释读，无法确定时可选存疑';
    return;
  }
  snapshot();
  row().reading = $('reading').value;
  row().status = '已校';
  save();
  select(index+1);
};
$('remove').onclick = () => {
  if (confirm('删除当前误框及其校记？可在本页撤销。')) change('删误框',[row()],[]);
};
$('merge').onclick = () => {
  const a = row(), b = draft().rows[index+1];
  if (a.column !== b.column && !confirm('相邻框跨栏，仍要合并吗？')) return;
  const box = a.box.map((v,i) => (i<2 ? Math.min : Math.max)(v,b.box[i]));
  change('合并',[a,b],[{...a, box, id:crypto.randomUUID(), status:'未校',
    origins:[...new Set([...a.origins,...b.origins])],
    reading:[a.reading,b.reading].filter(Boolean).join(' · '),
    notes:[a.notes,b.notes].filter(Boolean).join('\n')}]);
};
function move(delta) {
  const i = index+delta;
  snapshot();
  draft().edits.push({action:'调序',id:row().id,from:index,to:i});
  const {rows} = draft();
  [rows[i],rows[index]] = [rows[index],rows[i]];
  save();
  select(i);
  $('order').textContent = `已调序：第 ${i-delta+1} 框 → 第 ${i+1} 框。原图位置不变。`;
}
$('up').onclick = () => move(-1);
$('down').onclick = () => move(1);
$('prev').onclick = () => select(index-1);
$('next').onclick = () => select(index+1);
$('pending').onclick = () => {
  const {rows} = draft();
  for (let k=1; k<=rows.length; k++) {
    const i = (index+k)%rows.length;
    if (rows[i].status==='未校') return select(i);
  }
  $('error').textContent = '本页没有未校框';
};
$('jump').onchange = () => select($('jump').selectedIndex);
$('page').onchange = () => openPage($('page').selectedIndex);
for (const [id,delta] of [['minus',-25],['fit',0],['plus',25]]) {
  $(id).onclick = () => {
    zoom = delta ? Math.max(50, Math.min(400, zoom+delta)) : 100;
    $('paper').style.width = `${zoom}%`;
    $('layer').children[index]?.scrollIntoView({block:'nearest',inline:'nearest'});
  };
}
$('boxes').onchange = () => tool('');
for (const id of ['add','redraw','split','vertical']) $(id).onclick = () => tool(mode===id ? '' : id);
document.addEventListener('keydown', e => { if (e.key==='Escape') tool(''); });

function point(e) {
  const {left,top,width,height} = $('layer').getBoundingClientRect();
  return original().imageSize.map((size,i) => Math.max(0,Math.min(size,
    Math.round(size*(i ? (e.clientY-top)/height : (e.clientX-left)/width)))));
}
function rectangle(e) {
  const [x,y] = point(e);
  return [Math.min(x,start[0]),Math.min(y,start[1]),Math.max(x,start[0]),Math.max(y,start[1])];
}
$('layer').onpointerdown = e => {
  if (!mode || !e.isPrimary || e.button!==0) return;
  const pos = point(e);
  const r = row();
  if (mode==='split' || mode==='vertical') {
    if (pos.some((v,i) => v<=r.box[i] || v>=r.box[i+2])) {
      $('error').textContent = '请在选中框内部点分界线';
      return;
    }
    const axis = mode==='split' ? 1 : 0;
    const parts = [0,1].map(i => {
      const box = [...r.box];
      // Top first for stacked parts, right first for side-by-side parts.
      const cutStart = axis===1 ? i===1 : i===0;
      box[axis+(cutStart ? 0 : 2)] = pos[axis];
      return {...r,box,id:crypto.randomUUID(),...blank,notes:i ? '' : [r.notes,r.reading && `拆前：${r.reading}`].filter(Boolean).join('\n')};
    });
    change('拆框',[r],parts);
    return;
  }
  start = pos;
  $('layer').setPointerCapture(e.pointerId);
  const preview = document.createElement('i');
  preview.id = 'preview';
  preview.className = 'preview';
  $('layer').append(preview);
};
$('layer').onpointermove = e => {
  if (start && e.isPrimary) position($('preview'),rectangle(e));
};
$('layer').onpointercancel = () => tool('');
$('layer').onpointerup = e => {
  if (!start || !e.isPrimary) return;
  const box = rectangle(e);
  if (box[2]<=box[0] || box[3]<=box[1]) {
    tool('');
    $('error').textContent = '请拖出有宽度和高度的矩形';
    return;
  }
  if (mode==='redraw') change('重画',[row()],[{...row(),box,status:'未校'}]);
  else {
    const added = {...blank,id:crypto.randomUUID(),box,column:row()?.column ?? 1,kind:'谱字',origins:[]};
    const preceding = row() ? [row()] : [];
    change('补框',preceding,[...preceding,added],index+preceding.length);
  }
};

$('export').onclick = () => {
  const data = {version, fingerprint, prefill, coordinates:'original-pixel-xyxy-exclusive', pages, drafts};
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
  link.download = 'guqin-pages-review.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href),1000);
};
$('load').onclick = () => $('file').click();
$('file').onchange = async () => {
  const file = $('file').files[0];
  if (!file) return;
  $('file').value = '';
  try {
    const data = JSON.parse(await file.text());
    if (!confirm('载入将替换本批次全部草稿，请先导出备份。继续吗？')) return;
    restore(data);
    openPage(current);
    save();
  } catch (error) {
    $('error').textContent = `无法载入：${error.message}`;
  }
};
pages.forEach((p,i) => $('page').add(new Option(`${i+1} / ${pages.length}　${p.source}`,i)));
kinds.forEach(kind => $('kind').add(new Option(kind)));
$('scan').onload = drawCrop;
$('scan').onerror = () => { $('error').textContent = '原图无法解码'; };
openPage(0);
try {
  const cached = localStorage.getItem(key);
  if (cached) {
    restore(JSON.parse(cached));
    render(false);
    $('save').textContent = '已恢复本机草稿';
  }
} catch (error) {
  $('error').textContent = `无法恢复草稿：${error.message}`;
}
for (const event of ['pointerdown','keydown','wheel']) {
  document.addEventListener(event, () => { lastActive = Date.now(); });
}
setInterval(() => {
  if (!document.hidden && Date.now()-lastActive<60000) {
    draft().seconds++;
    if (draft().seconds%10===0) { stats(); save(); }
  }
},1000);
window.addEventListener('pagehide',save);
