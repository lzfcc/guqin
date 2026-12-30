import test from 'node:test';
import assert from 'node:assert/strict';
import {validateReview, validateRecut, validateSelective, validateConfirmation} from '../scripts/book_gate.mjs';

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
