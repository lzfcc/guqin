import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';

const bare = ["日？六三","名七三挑？","勾二","？七挑六","？","大七挑六","大五挑四","散勾三","大十二挑五","大四挑五","大九勾四","大五六挑七","名十二？勾三","历六","散勾二","大七挑七","名七九六挑？","名大勾三","散挑七","大七挑七"];
const aided = ["撮名外六散三","名七半掐起","勾二","就挑六","注挑七","大七挑六","大五挑四","散勾三","大十挑五","大四挑五","大九勾四","大五六挑七","中十一注勾三","历六","散勾二","大七挑七","名七九六掐起","名外勾三","散托七","大七挑七"];
const results = JSON.parse(readFileSync(new URL('./retrieval/results.json', import.meta.url),'utf8'));
const quiz = results.gradient_cross.filter((row, index) => index % 15 === 7).slice(0, 20);
const clean = text => text.replace(/\s/g, '');
const answers = quiz.map(row => clean(row.target));
const first = quiz.map(row => clean(Object.keys(row.candidates)[0]));
for (const [method, predictions] of Object.entries({bare, first, aided})) {
  assert.equal(predictions.length, 20);
  const hits = predictions.flatMap((prediction, index) => clean(prediction) === answers[index] ? [index + 1] : []);
  console.log(method, hits.length, hits.join(','));
}
quiz.forEach((row, index) => console.log(index + 1, row.id, answers[index], bare[index], first[index], aided[index]));