import test from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {mkdtempSync, readFileSync, rmSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {draftsFromResult, fromReview, toReview} from '../scripts/result.mjs';

const record = {id:'g1', originalPixelXYXY:[388,121,425,161], aiKind:'谱字',
  originalText:'大四池？', aiText:'大四 · 注 · 挑七', reviewHint:'注待核',
  originalVerdict:'不符', verdict:'存疑', boundary:'合适', reading:'大四…', notes:'保留疑点'};
const input = records => ({version:'guqin:columns:20261221:v2', columns:[{source:'page.webp', title:'首列', note:'漏字待核', records}]});

test('原读、辅助读法、人工意见与小字分别保存', () => {
  const note = {...record, id:'n1', aiKind:'小字', originalText:'上三二', aiText:'上三二', verdict:'相符'};
  const result = JSON.parse(JSON.stringify(fromReview(input([record, note]), {g1:{'示例例字':1}})));
  const [glyph, annotation] = result.columns[0].regions;
  assert.equal(result.columns[0].note, '漏字待核');
  assert.deepEqual(glyph.box, record.originalPixelXYXY);
  assert.deepEqual(glyph.candidates.map(item=>item.text), [record.originalText,record.aiText]);
  assert.deepEqual(glyph.review, {boundary:'合适',verdicts:{direct:'不符',retrieval:'存疑'},reading:'大四…',notes:'保留疑点'});
  assert.deepEqual(annotation.review.verdicts, {direct:'相符'});
  assert.equal(annotation.candidates.length, 1);
});

test('同一谱页的两列分别保留列号和校记', () => {
  const data = input([record]);
  data.columns[0].id = 'test01';
  data.columns.push({...data.columns[0], id:'test01b', title:'次列', note:'承前', records:[{...record,id:'g2'}]});
  const {columns} = fromReview(data, {g1:{'示例例字':1},g2:{'示例例字':2}});
  assert.deepEqual(columns.map(column=>[column.id,column.note]), [['test01','漏字待核'],['test01b','承前']]);
});

test('谱字候选关联稳定的参考图 ID 与标签', () => {
  const refs = {g1:{'大五六注挑七':296,'大五注挑五':11062}};
  const result = fromReview(input([record]), refs);
  assert.deepEqual(result.columns[0].regions[0].candidates[1].evidence, [
    {id:'twg-296.jpg', label:'大五六注挑七'},
    {id:'twg-11062.jpg', label:'大五注挑五'}
  ]);
});

test('外部任务即使复用旧框号也不能误取实验谱例', t => {
  const dir = mkdtempSync(join(tmpdir(),'guqin-'));
  t.after(()=>rmSync(dir,{recursive:true,force:true}));
  const page = join(dir,'page.json'), refs = join(dir,'refs.json'), out = join(dir,'out.json');
  const cli = fileURLToPath(new URL('../scripts/result.mjs',import.meta.url));
  writeFileSync(page,JSON.stringify(input([{...record,id:'test01-2'}])));
  writeFileSync(refs,JSON.stringify({'test01-2':{新例:42}}));
  const run = (...args)=>execFileSync(process.execPath,[cli,page,out,...args],{stdio:'pipe'});
  assert.throws(()=>run(),/谱例/);
  run('--refs',refs);
  const result = JSON.parse(readFileSync(out,'utf8'));
  assert.deepEqual(result.columns[0].regions[0].candidates[1].evidence,[{id:'twg-42.jpg',label:'新例'}]);
});

test('标准结果回放到评审草稿时保留人工判断、证据与原图尺寸', () => {
  const data = input([
    {...record,id:'test01-1'},
    {...record,id:'test01-2',originalPixelXYXY:[407,75,427,115],
      aiKind:'小字',originalText:'上三二',aiText:'上三二',
      originalVerdict:undefined,verdict:'相符'}
  ]);
  data.columns[0].id = 'test01';
  data.columns[0].imageSize = [1200,1800];
  const refs = {'test01-1':{'大五六注挑七':296}};
  const standard = fromReview(data, refs);
  const review = toReview(standard);
  assert.deepEqual(review.columns[0].imageSize, [1200,1800]);
  assert.deepEqual(review.columns[0].records[0].evidence, [
    {id:'twg-296.jpg',label:'大五六注挑七'}
  ]);
  const drafts = draftsFromResult(standard, [{
    id:'test01',source:'page.webp',title:'首列',rows:[
      [388,121,425,161,'谱字','大四池？'],
      [407,75,427,115,'小字','上三二']
    ]
  }]);
  assert.equal(drafts['test01-1'].aidedVerdict, '存疑');
  assert.equal(drafts['test01-1'].originalVerdict, '不符');
  assert.deepEqual(drafts['test01-1'].evidence, [{id:'twg-296.jpg',label:'大五六注挑七'}]);
  assert.deepEqual(drafts.__imageSizes['page.webp'], [1200,1800]);
});

test('拒绝未知版本、重复框与空框', () => {
  assert.throws(()=>fromReview({version:'other'}), /v2/);
  assert.throws(()=>fromReview(input([record,record]), {g1:{'示例例字':1}}), /重复/);
  assert.throws(()=>fromReview(input([{...record,originalPixelXYXY:[1,2,1,3]}])), /坐标/);
});

test('拒绝缺少谱例证据的辅助候选', () => {
  assert.throws(()=>fromReview(input([record])), /谱例证据/);
  const result = fromReview(input([record]), {g1:{'示例例字':1}});
  result.columns[0].regions[0].candidates[1].evidence = [];
  assert.throws(()=>toReview(result), /谱例证据/);
});

test('回放拒绝丢失判定、候选、校记或坐标约定的标准结果', () => {
  const data = input([{...record,id:'c-1'}]);
  data.columns[0].id = 'c';
  const template = [{id:'c',source:'page.webp',title:'首列',
    rows:[[...record.originalPixelXYXY,record.aiKind,record.originalText]]}];
  const result = fromReview(data, {'c-1':{示例:1}});
  assert.deepEqual(fromReview(toReview(result)), result);
  for (const damage of [
    (r, data) => { data.coordinates = 'xywh'; },
    r => delete r.review,
    r => delete r.review.notes,
    r => delete r.review.verdicts.direct,
    r => { r.review.verdicts.retrieval = '未知'; },
    r => r.candidates.pop(),
    r => r.candidates.push(r.candidates[0]),
    r => { r.candidates[1].text = null; }
  ]) {
    const copy = structuredClone(result);
    damage(copy.columns[0].regions[0],copy);
    assert.throws(()=>draftsFromResult(copy,template), /坐标|判定|评审|候选/);
  }
});