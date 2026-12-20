import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const bare = '大四挑七 散勾五 大七挑五 挑六 大八挑三 勾三 中九勾二 ？勾六 ？勾六 散勾四 大七挑五 大九？一 抹挑五 勾四 散挑六 中八？勾二 名六勾三 大九挑七 大七七挑七 散勾四'.split(' ');
// The three independent assisted runs returned identical strings.
const aided = '大四挑七 散勾五 大七挑五 挑六 大八挑三 勾三 中九勾二 绰勾六 绰勾六 散勾四 大七挑五 大九罨一 抹挑五 勾四 散托六 中外注勾二 名十八勾三 就挑七 大七七挑七 散勾四'.split(' ');
const rows = JSON.parse(readFileSync(new URL('comparison/s11.json', import.meta.url)));
assert.equal(rows.length, 2408);
rows.forEach(({id, refs, rank, target}, pos) => {
  assert.equal(id, 3094 + pos);
  assert.equal(new Set(refs.map(([, label]) => label)).size, 5);
  assert.equal(refs.findIndex(([, label]) => label === target) + 1, rank ?? 0);
  for (const [ref] of refs) assert((ref < 3094 && ref % 10 !== 1) || (ref > 5501 && ref <= 13607));
});
console.log('Top 1/3/5', [1,3,5].map(limit => rows.filter(row => row.rank && row.rank <= limit).length));
const quiz = rows.filter((row, pos) => pos % 120 === 60);
assert.equal(quiz.length, 20);
for (const [name, answers] of Object.entries({bare, first:quiz.map(row => row.refs[0][1]), aided})) {
  assert.equal(answers.length, quiz.length);
  const hits = quiz.flatMap((row, pos) => answers[pos] === row.target ? [pos+1] : []);
  console.log(name, hits.length, hits.join(','));
}
quiz.forEach(({id,target,rank,refs}, pos) => console.log(pos+1,id,target,rank,bare[pos],refs[0][1],aided[pos]));

const hard = JSON.parse(readFileSync(new URL('comparison/hard.json', import.meta.url)));
assert.equal(new Set(hard.map(row => row.target)).size, 20);
assert.equal(hard.filter(row => row.covered).length, 10);
for (const row of hard) {
  assert.deepEqual(row, rows[row.id - 3094]);
  assert.equal(row.rank, null);
}
const predictions = {
  k0: '大七上勾六 大七九？勾六 大六二托七 名七上勾六 大六一？挑七 大六一挑七 大七上挑五 大七上勾四 大七六？二 名外六托？ 上挑二 大七挑四 大九上勾三 名十三挑四 大九撮七五 大六五撮七五 大八勾四 名十勾四 名外挑一 跪五九勾三',
  k1: '大七上勾六 大七九注勾踢六 大六三挑七 名七？勾六 大六二注挑七 大六二挑七 大七挑五 大七绰勾四 大七六罨二 名外掐起 上挑二 大七六挑四 大九上勾三 名十三挑四 大九撮七散五 大六七撮七散五 大八勾踢四 名十一勾四 名外挑二 跪五九勾三',
  k3: '大七绰勾六 大七九注勾踢六 大六二挑七 名七勾六 大六二注挑七 大六二挑七 大七挑五 大七绰勾四 大七罨三 名外掐起 绰挑三 大七六挑四 大九绰勾三 名十三挑四 大九撮七散五 大六半撮七散五 大八勾踢四 名十勾四 名外挑二 跪五九勾三',
  k5: '大七绰勾六 大七九注勾踢六 大六二挑七 名七绰勾六 大六二注挑七 大六二挑七 大七绰挑五 大七绰勾四 大七罨三 名外掐起 绰挑二 大七八挑四 大九绰勾三 名十三挑四 大九撮七散五 大六二撮七散五 大八勾踢四 名十绰勾四 名外挑二 跪五九勾三',
};
for (const [method, text] of Object.entries(predictions)) {
  const answers = text.split(' ');
  assert.equal(answers.length, hard.length);
  const hits = hard.filter((row, index) => row.target === answers[index]);
  console.log(method, hits.length, 'in library', hits.filter(row => row.covered).length, 'hits', hits.map(row => hard.indexOf(row)+1).join(','));
}
hard.forEach((row, index) => console.log(index+1, row.id, row.covered, row.target));