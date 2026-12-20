import test from 'node:test';
import assert from 'node:assert/strict';
import {fromReview} from '../scripts/result.mjs';

const record = {id:'g1', originalPixelXYXY:[388,121,425,161], aiKind:'谱字',
  originalText:'大四池？', aiText:'大四 · 注 · 挑七', reviewHint:'注待核',
  originalVerdict:'不符', verdict:'存疑', boundary:'合适', reading:'大四…', notes:'保留疑点'};
const input = records => ({version:'guqin:columns:20261221:v2', columns:[{source:'page.webp', title:'首列', note:'漏字待核', records}]});

test('原读、辅助读法、人工意见与小字分别保存', () => {
  const note = {...record, id:'n1', aiKind:'小字', originalText:'上三二', aiText:'上三二', verdict:'相符'};
  const result = JSON.parse(JSON.stringify(fromReview(input([record, note]))));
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
  const {columns} = fromReview(data);
  assert.deepEqual(columns.map(column=>[column.id,column.note]), [['test01','漏字待核'],['test01b','承前']]);
});

test('拒绝未知版本、重复框与空框', () => {
  assert.throws(()=>fromReview({version:'other'}), /v2/);
  assert.throws(()=>fromReview(input([record,record])), /重复/);
  assert.throws(()=>fromReview(input([{...record,originalPixelXYXY:[1,2,1,3]}])), /坐标/);
});