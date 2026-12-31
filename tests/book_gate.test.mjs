import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import {validateReview, validateRecut, validateSelective, validateConfirmation, validateNotes, validateActions, validateNoteGroups} from '../scripts/book_gate.mjs';

test('score navigation follows printed order across shared pages and recut frame IDs', () => {
  const read = path => readFileSync(new URL('../'+path,import.meta.url),'utf8');
  const build = runInNewContext(read('web/catalog.js')+'\nscoreCatalog');
  for (const name of ['sqmp','wzz']) {
    const {baseline} = JSON.parse(read(`data/knowledge/books/${name}.json`));
    const data = JSON.parse(read(`data/baselines/${baseline}.json`));
    const {pieces,locations} = build(name,data.pages);
    const at = id => locations.get(id);
    if (name === 'sqmp') {
      assert.equal(at('p012-65').piece.title,'遯世操');
      assert.equal(at('p012-135').piece.title,'廣陵散');
      assert.equal(at('p016-145').section.title,'正聲');
      assert.equal(at('p064-181').piece.title,'神品古商意');
      assert.equal(at('p092-41').piece.title,'徵意');
      assert.equal(at('p008-3'),undefined);
      assert.equal(pieces.at(-1).title,'秋鴻');
    } else {
      assert.equal(at('p134-1').piece.title,'洞天春曉');
      assert.equal(at('p140-2004').section.title,'其九');
      assert.equal(at('p144-1128').section.title,'其十四');
      assert.equal(at('p145-1116').piece.title,'洞天春曉');
    }
    for (const piece of pieces) {
      assert.equal(at(piece.id).piece,piece);
      for (const section of piece.sections) assert.equal(at(section.id).section,section);
    }
  }
});

test('note groups only annotate contiguous actions in one column', () => {
  const {original} = fixture();
  const notes = ['上半','略吟','下七'].map((candidate,i) =>
    ({id:`p001-${i+2}`,column:1,kind:'小字',candidate}));
  original.pages[1].regions.push(...notes);
  const book = structuredClone(original);
  book.review = 'groups';
  for (const r of book.pages[1].regions.slice(1)) r.group = notes[0].id;
  const audit = {groups:[[notes[0].id,notes[2].id]]};
  const check = () => validateNoteGroups(book,original,audit);
  check();
  notes[1].column = book.pages[1].regions[2].column = 2;
  assert.throws(check);
  notes[1].column = book.pages[1].regions[2].column = 1;
  notes[1].kind = book.pages[1].regions[2].kind = '谱字';
  assert.throws(check);
  notes[1].kind = book.pages[1].regions[2].kind = '小字';
  book.pages[1].regions[2].candidate = '吟';
  assert.throws(check);
});

test('action recuts preserve note text, non-notes and old links without reusing IDs', () => {
  const {original} = fixture();
  const page = original.pages[1];
  page.imageSize = [100,100];
  const notes = ['略','吟'].map((candidate,i) => ({
    id:`p001-${i+2}`,column:1,kind:'小字',candidate,box:[10,10+i*30,40,40+i*30]}));
  page.regions.push(...notes);
  const book = structuredClone(original);
  book.review = 'actions';
  const result = {id:'p001-4',column:1,kind:'小字',candidate:'略吟',box:[10,10,40,70],
    addedIn:14,confidence:'低',confidenceScore:0.2,basis:'按动作重框：略吟'};
  book.pages[1].regions.splice(1,2,result);
  book.pages[1].retiredFrames = Object.fromEntries(notes.map(original =>
    [original.id,{original,mergedInto:result.id}]));
  const audit = {base:'demo-v13',groups:[{page:1,order:notes.map(r=>r.id),outputs:[result.id]}]};
  const check = () => validateActions(book,original,audit);
  check();
  result.candidate = '吟';
  assert.throws(check);
  result.candidate = '略吟';
  result.box[2]++;
  assert.throws(check);
  result.box[2]--;
  notes[0].confirmedReading = true;
  assert.throws(check);
  delete notes[0].confirmedReading;
  book.pages[1].regions[0].box[1]++;
  assert.throws(check);
});

test('a printed technique may correct an unconfirmed glyph only with a matching plate', () => {
  const {original} = fixture();
  const old = original.pages[1].regions[0];
  old.candidate = '齊撮';
  const book = structuredClone(original);
  book.review = 'updated';
  const r = book.pages[1].regions[0];
  Object.assign(r,{candidate:'反撮',basis:'反形下接撮干',previous:'齊撮',previousV15:'齊撮',auditStatus:'改判'});
  const audit = {version:'guqin.print-review/1',base:'demo-v15',rows:{[old.id]:{
    original:'齊撮',reading:'反撮',sourcePage:110,reason:r.basis,refs:['110-5'],mode:'direct'}}};
  const atlas = [{id:'110-5',label:'反撮',kind:'谱字'}];
  const check = () => validateNotes(book,original,audit,atlas);
  check();
  atlas[0].label = '撮';
  assert.throws(check);
  atlas[0].label = '反撮';
  old.confirmedReading = true;
  assert.throws(check);
});

test('a wrapped modifier moves only to the following action, preserving old links', () => {
  const {original} = fixture();
  const group = 'p001-2';
  const left = {id:group,kind:'小字',column:1,group,box:[40,10,60,70],candidate:'分欠'};
  const right = {...left,id:'p001-3',box:[10,10,30,40],candidate:'逗'};
  original.pages[1].regions.push(left,right);
  const book = structuredClone(original);
  book.review = 'updated';
  const ids = ['p001-4','p001-5'];
  const audit = {version:'guqin.print-review/1',base:'demo-v16',rows:{},
    moves:[{page:1,first:group,cut:40,ids}]};
  const page = book.pages[1];
  page.retiredFrames = {};
  for (const [i,old] of [left,right].entries()) {
    const reading = ['分開','次逗'][i];
    const reason = '欠形限定第二声';
    audit.rows[ids[i]] = {original:old.candidate,reading,sourcePage:123,reason,mode:'analogy',refs:['123-8','122-3']};
    page.retiredFrames[old.id] = {original:old,mergedInto:ids[i]};
    Object.assign(page.regions[i+1], {id:ids[i],group:ids[0],addedIn:17,previous:old.candidate,
      previousV16:old.candidate,candidate:reading,basis:reason,auditStatus:'改判',confidence:'低',confidenceScore:0.2});
  }
  page.regions[1].box[3] = 40;
  page.regions[2].parts = [[40,40,60,70],right.box];
  page.regions[2].box = [10,10,60,70];
  const check = () => validateNotes(book,original,audit,[{id:'123-8'},{id:'122-3'}]);
  check();
  page.regions[2].parts[0][1]++;
  assert.throws(check);
  page.regions[2].parts[0][1]--;
  left.confirmedReading = true;
  assert.throws(check);
  delete left.confirmedReading;
  const first = {id:'p001-6',kind:'小字',column:1,group:'p001-6',candidate:'吟'};
  original.pages[1].regions.splice(1,0,first);
  page.regions.splice(1,0,first);
  for (const r of [left,right,...page.regions.slice(2)]) r.group = first.id;
  check();
  right.group = 'p001-3';
  assert.throws(check);
});

test('small-note readings preserve boxes, hand corrections and review provenance', () => {
  const {book,original} = fixture();
  const old = original.pages[1].regions[0];
  Object.assign(old,{kind:'小字',candidate:'省'});
  const r = book.pages[1].regions[0];
  Object.assign(r,{kind:'小字',candidate:'少息',previous:'省',previousV10:'省',
    basis:'卷一少下目形略停',auditStatus:'改判'});
  book.review = 'new';
  const audit = {base:'demo-v10',rows:{'p001-1':{original:'省',reading:'少息',
    reason:r.basis,sourcePage:115}}};
  const check = () => validateNotes(book,original,audit);
  assert.doesNotThrow(check);
  r.box[0]++;
  assert.throws(check);
  r.box[0]--;
  r.confirmedReading = true;
  assert.throws(check);
  delete r.confirmedReading;
  old.confirmedReading = true;
  assert.throws(check);
  delete old.confirmedReading;
  old.kind = '谱字';
  assert.throws(check);
});

test('follow-up confirmation only resolves named pending frames and preserves the prior reading', () => {
  const {book,original} = fixture();
  book.review = 'updated';
  original.pages[1].regions[0].auditStatus = '待核';
  const r = book.pages[1].regions[0];
  const audit = {base:'demo-v9',page:1,confirmations:{'p001-1':{reading:'剔四',reason:'斜撇穿口，内四'}}};
  Object.assign(r,{candidate:'剔四',previous:'勾四',previousV9:'勾四',confidence:'高',
    confidenceScore:1,confirmedReading:true,auditStatus:'改判',basis:'斜撇穿口，内四'});
  const check = () => validateConfirmation(book,original,audit);
  assert.doesNotThrow(check);
  r.previousV9 = '勾五';
  assert.throws(check);
  r.previousV9 = '勾四';
  original.pages[1].regions[0].confirmedReading = true;
  assert.throws(check);
});

test('selective review rejects missing blind reads, hidden conflicts and unconfirmed promotions', () => {
  const {original,book} = fixture();
  const page = book.pages[1];
  page.selectiveReview = true;
  const audit = {page:1, base:'demo-v1', blind:{'p001-1':'勾四'}, rows:{}, confirmations:{},
    controls:[], focus:[]};
  const check = () => validateSelective(book,original,audit);
  assert.throws(check); // a single clean frame is always sampled
  audit.blind['p001-1']='剔四';
  assert.throws(check);
  delete audit.blind['p001-1'];
  assert.throws(check);
  page.regions[0].confirmedReading = true;
  audit.blind['p001-1']='勾四';
  assert.throws(check);
});

test('selective review validates an actual disagreement without relying on file hashes', () => {
  const {book,original} = fixture();
  const page = book.pages[1];
  page.selectiveReview = true;
  const reason = '勹顶下仅一横，另见右钩';
  Object.assign(page.regions[0], {basis:reason,blind:'勾一',comparisonReading:'勾一',
    previousV1:'勾四',candidate:'勾一',auditStatus:'改判'});
  const task = {first:'勾四',blind:'勾一',comparison:'勾一',requiredChecks:['innerStrokes'],
    refs:{twg:[{id:'twg-1',label:'勾一'}]},decision:{reading:'勾一',reason,checks:{innerStrokes:1}}};
  const audit = {page:1,base:'demo-v1',blind:{'p001-1':'勾一'},rows:{'p001-1':task},
    confirmations:{},controls:[],focus:[],order:['p001-1']};
  const check = () => validateSelective(book,original,audit);
  assert.doesNotThrow(check);
  delete task.decision.checks.innerStrokes;
  assert.throws(check);
});

function fixture() {
  const frame = {id:'p001-1',kind:'谱字',box:[1,2,3,4],candidate:'勾四',confidence:'低',confidenceScore:0.2};
  const original = {sha256:'pdf',pages:{1:{sha256:'scan',regions:[frame]}}};
  const book = structuredClone(original);
  const audit = {blind:['勾四'], order:['p001-1'], rows:{'p001-1':{
    first:'勾四', comparison:'勾四', reading:'勾四', reason:'右钩内有四，无口及上盖', refs:['twg-27','twg-769'],
    field:'动作', status:'保留'
  }}};
  return {book,original,audit};
}

test('a recut draft cannot reuse IDs, overwrite confirmed text or claim review', () => {
  const {book,original} = fixture();
  const page = book.pages[1];
  page.regions[0].id = 'p001-2';
  page.regions[0].addedIn = 7;
  page.imageSize = original.pages[1].imageSize = [10,10];
  page.recutFrom = 'wzz-v6';
  const check = () => validateRecut(book,original,[1],'wzz-v6');
  assert.doesNotThrow(check);
  page.glyphsReviewed = true;
  assert.throws(check);
  delete page.glyphsReviewed;
  page.regions[0].id = 'p001-1';
  assert.throws(check);
  page.regions[0].id = 'p001-2';
  original.pages[1].regions[0].confirmedReading = true;
  assert.throws(check);
});

test('requires actual coverage, independent reading and two distinct references', () => {
  const {book,original,audit} = fixture();
  assert.doesNotThrow(()=>validateReview(book,original,audit));
  for (const change of [a=>delete a.rows['p001-1'],a=>a.blind.pop(),a=>a.blind[0]='',
    a=>a.order.push('p001-1'),a=>a.rows['p001-1'].refs.fill('twg-27'),a=>a.blind[0]='挑四',
    a=>{a.blind[0]='勾二';a.rows['p001-1'].status='待核';},
    a=>a.rows['p001-1'].reason='同上',a=>a.rows['p001-1'].reading='剔四']) {
    const bad = structuredClone(audit);
    change(bad);
    assert.throws(()=>validateReview(book,original,bad));
  }
});

test('rejects reused evidence after image, box, confidence or protected text changes', () => {
  for (const change of [p=>p.sha256='other',p=>p.regions[0].box[0]++,p=>p.regions.pop(),
    p=>delete p.regions[0].confidenceScore,p=>p.regions[0].confidenceScore=1]) {
    const {book,original,audit} = fixture();
    change(book.pages[1]);
    assert.throws(()=>validateReview(book,original,audit));
  }
  const {book,original,audit} = fixture();
  original.pages[1].regions[0].confirmedReading=true;
  assert.throws(()=>validateReview(book,original,audit));
});
