import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { DraftTracker, cleanSuggestions, parseObject, relevantPatterns, historyCandidates, pickedCard } from '../hooks/core.js';

function type(draft, text) {
  for (const c of text) {
    const before = draft.text;
    draft.edited({ origin: { kind: 'composer' }, text: before, start: before.length,
      end: before.length, inputText: c, key: { key: c } }, { text: before + c });
  }
}
const submit = text => ({ text, origin: { kind: 'composer' } });

test('independently typed replies qualify; identical recalled drafts do not', () => {
  const d = new DraftTracker(); type(d, 'Check latency');
  assert.equal(d.classify(submit(d.text)).eligible, true);
  assert.equal(new DraftTracker().classify(submit('Check latency')).eligible, false);
});
test('selecting then editing or replacing the whole suggestion never qualifies', () => {
  const d = new DraftTracker(); d.taint('selected_or_edited_suggestion', 's1'); d.filled('Run tests');
  d.edited({ origin: { kind: 'composer' }, text: d.text, start: 0, end: d.text.length,
    inputText: '', key: { key: 'backspace' } }, { text: '' });
  type(d, 'Discuss the architecture instead');
  assert.equal(d.classify(submit(d.text)).eligible, false);
  assert.equal(d.classify(submit(d.text)).selection, 's1');
  d.reset(); type(d, 'Next independently written reply');
  assert.equal(d.classify(submit(d.text)).eligible, true);
});
test('pastes, rewritten edits, notifications, commands and paused learning are excluded', () => {
  const d = new DraftTracker();
  d.edited({ origin: { kind: 'composer' }, text: '', start: 0, end: 0, inputText: 'paste' }, { text: 'paste' });
  assert.equal(d.classify(submit('paste')).eligible, false);
  d.reset(); type(d, 'hello');
  for (const kind of ['plugin', 'sdk', 'unclassified', 'bridge', 'scheduled-trigger', 'task-notification']) {
    assert.equal(d.classify({ text: d.text, origin: { kind } }).eligible, false);
  }
  assert.equal(d.classify(submit('hello'), true).eligible, false);
  d.reset(); type(d, '/afterline status');
  assert.equal(d.classify(submit(d.text)).eligible, false);
  d.reset(); d.edited({ origin: { kind: 'composer' }, text: '', start: 0, end: 0,
    inputText: 'x', key: { key: 'x' } }, { text: 'model rewrite' });
  assert.equal(d.classify(submit(d.text)).eligible, false);
});
test('a draft typed after the box was cleared unseen (e.g. a slash command) qualifies', () => {
  const d = new DraftTracker(); type(d, '/plugin');
  const fresh = 'generally, examine the low hanging fruit';
  let before = '';
  for (const c of fresh) {
    d.edited({ origin: { kind: 'composer' }, text: before, start: before.length,
      end: before.length, inputText: c, key: { key: c } }, { text: before + c });
    before += c;
  }
  assert.equal(d.classify(submit(fresh)).eligible, true);
});
test('an assisted draft cleared unseen keeps its provenance', () => {
  const d = new DraftTracker(); d.taint('selected_or_edited_suggestion', 's1'); d.filled('Run tests');
  d.edited({ origin: { kind: 'composer' }, text: '', start: 0, end: 0,
    inputText: 'x', key: { key: 'x' } }, { text: 'x' });
  assert.equal(d.classify(submit('x')).eligible, false);
});
test('typed response remains eligible without choosing a displayed option', () => {
  const d = new DraftTracker(); type(d, 'Please explain the tradeoff first');
  assert.equal(d.classify(submit(d.text)).source, 'independently_typed');
});
test('retrieval excludes other projects, candidates, conflicts, forgotten preferences', () => {
  const base = { trigger: 'after implementation', preference: 'measure latency', tags: ['latency'] };
  const profile = { patterns: [
    { ...base, id: 'a', status: 'active', scope: 'project', project: '/a' },
    { ...base, id: 'b', status: 'active', scope: 'project', project: '/b' },
    { ...base, id: 'c', status: 'candidate', scope: 'global' },
    { ...base, id: 'd', status: 'mixed', scope: 'global' },
    { ...base, id: 'e', status: 'active', scope: 'global' },
  ] };
  assert.deepEqual(relevantPatterns(profile, '/a', 'latency').map(p => p.id), ['a', 'e']);
});
test('suggestion retrieval requires a tag or two meaningful shared words', () => {
  const profile = { patterns: [
    { id: 'a', status: 'active', scope: 'project', project: '/a',
      trigger: 'after implementation', preference: 'measure local latency', tags: ['performance'] },
  ] };
  const get = context => relevantPatterns(profile, '/a', context, 8, { requireMatch: true });
  assert.equal(get('After this, please check the package name.').length, 0);
  assert.equal(get('The performance results are ready.').length, 1);
  assert.equal(get('Local latency is currently unmeasured.').length, 1);
});
test('history does not automatically trust user role; tool output and synthetic wrappers filtered', () => {
  const rows = historyCandidates([
    { role: 'assistant', text: 'Implementation done', uuid: 'a' },
    { role: 'user', text: 'Run benchmarks', uuid: 'b' },
    { role: 'user', text: 'tool output', uuid: 'c', toolResults: [{}] },
    { role: 'user', text: '<task-notification>done</task-notification>', uuid: 'd' },
    { role: 'user', text: '/compact', uuid: 'e' },
  ]);
  assert.equal(rows.length, 1); assert.equal(rows[0].previous, 'Implementation done');
  assert.equal(rows[0].eligible, undefined);
});
test('suggestions reject malformed payloads, escape codes, commands and duplicates', () => {
  assert.throws(() => parseObject('not JSON'));
  const ids = new Set(['p_test']);
  assert.throws(() => cleanSuggestions({}, ids));
  const good = { pattern_id: 'p_test', label: 'Run tests', prompt: 'Run the tests please' };
  assert.deepEqual(cleanSuggestions({ suggestions: [good, good,
    { ...good, label: 'Bad', prompt: '/clear' }, { ...good, label: '\x1b[H', prompt: 'Oops' },
    { label: 'No preference', prompt: 'Explain the summary' },
    { ...good, pattern_id: 'p_unknown', prompt: 'Explain the summary' }] }, ids), [good]);
  assert.deepEqual(parseObject('```json\n{"suggestions":[]}\n```'), { suggestions: [] });
});
test('suggestions are capped at the configured count', () => {
  const ids = new Set(['p_test']);
  const many = { suggestions: [1, 2, 3, 4, 5].map(i => ({ pattern_id: 'p_test', label: `L${i}`, prompt: `P${i}` })) };
  assert.equal(cleanSuggestions(many, ids).length, 3);
  assert.equal(cleanSuggestions(many, ids, 5).length, 5);
  assert.equal(cleanSuggestions(many, ids, 1).length, 1);
});
test('only a bare digit within range in an empty box picks a suggestion', () => {
  const cards = [{ id: 'a' }, { id: 'b' }];
  const edit = (text, inputText, key = { key: inputText }) => ({ text, inputText, key });
  assert.equal(pickedCard(edit('', '2'), cards).id, 'b');
  assert.equal(pickedCard(edit('', '3'), cards), undefined);
  assert.equal(pickedCard(edit('x', '1'), cards), undefined);
  assert.equal(pickedCard(edit('', '12'), cards), undefined);
  assert.equal(pickedCard({ text: '', inputText: '1' }, cards), undefined);
});
test('the mod has no network access: no fetch, sockets or HTTP, and runs only the local store', () => {
  for (const file of ['../hooks/register.js', '../hooks/core.js']) {
    const source = readFileSync(new URL(file, import.meta.url), 'utf8');
    assert.doesNotMatch(source, /\bfetch\s*\(|XMLHttpRequest|WebSocket|https?:\/\/|require\(|node:(net|http|https|dgram|tls)/);
    for (const call of source.match(/process\.run\([^)]*\)/g) || []) assert.match(call, /scripts\/store\.py/);
  }
});
