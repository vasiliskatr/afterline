// Runs in Claude Code's actual mod runtime. Models and disk IO are mocked;
// the Python store has separate real-file/concurrency tests.
import { test, expect, mock } from 'claude-code/testing';

function world(on: any) {
  const clock = mock.clock(on, { now: 1000 });
  const toasts: string[] = [], configured: any[] = [], events: any[] = [], learned: any[] = [], systems: any[] = [], requests: any[] = [], reviews: any[] = [];
  let text = '', sequence = 0, failModel = false, delayed = false;
  let delayedWork = '', failLearning = false;
  let nextLearnedPattern: any;
  const profile: any = { settings: { paused: false, guide: true, model: 'haiku', consolidate_every: 0 },
    patterns: [], forgotten_pattern_ids: [], updated_at: '2026-01-01T00:00:00+00:00',
    stats: { eligible_interactions: 0, excluded_interactions: 0, unreviewed_patterns: { global: 0, projects: {} } } };
  let transcript: any[] = [{ role: 'assistant', text: 'Feature completed; unit tests passed.', toolUses: [], uuid: 'a1' }];
  on('session.id', () => ({ value: 'test-session' }));
  on('session.root', () => ({ value: '/test/project' }));
  on('session.start', (_: any, e: any) => ({ cwd: e.cwd }));
  on('session.end', (_: any, e: any) => ({ sessionId: e.sessionId }));
  on('session.messages', () => ({ value: transcript }));
  on('command.register', () => ({ value: { command: 'afterline' } }));
  on('ui.toast', (_: any, e: any) => { toasts.push(e.text); return { value: undefined }; });
  on('config.set', (_: any, e: any) => { configured.push([e.key, e.value]); return { value: e.value }; });
  on('prompt.read', () => ({ value: { text, cursor: text.length } }));
  on('prompt.edit', (_: any, e: any) => {
    text = e.text.slice(0, e.start) + e.inputText + e.text.slice(e.end);
    return { text, cursor: e.start + e.inputText.length };
  });
  on('prompt.fill', (_: any, e: any) => { text += e.text; return { isFilled: true }; });
  on('prompt.submit', (_: any, e: any) => {
    transcript.push({ role: 'user', text: e.text, toolUses: [], uuid: `u${++sequence}` });
    text = ''; return { text: e.text, context: e.context, origin: e.origin };
  });
  on('turn.start', (_: any, e: any) => ({ turnId: e.turnId }));
  on('turn.complete', (_: any, e: any) => ({ text: e.answer }));
  on('process.run', (_: any, e: any) => {
    const data = JSON.parse(e.init.stdin), action = e.argv[2];
    const result: any = {};
    if (action === 'append') events.push(data);
    if (action === 'learn') {
      learned.push(data);
      if (nextLearnedPattern) {
        profile.patterns = [nextLearnedPattern];
        nextLearnedPattern = undefined;
      }
    }
    if (action === 'settings') profile.settings = { ...profile.settings, ...data };
    if (action === 'consolidate') {
      reviews.push(data);
      if (data.project === null) profile.stats.unreviewed_patterns.global = 0;
      else delete profile.stats.unreviewed_patterns.projects[data.project];
      result.consolidated = data.groups.length;
    }
    profile.stats.eligible_interactions = events.filter(x => x.type === 'interaction' && x.eligible).length;
    profile.stats.excluded_interactions = events.filter(x => x.type === 'interaction' && !x.eligible).length;
    const pending = events.filter(x => x.type === 'interaction' && x.eligible && !learned.some(y => y.evidence_id === x.id));
    return { value: { exitCode: 0, stdout: JSON.stringify({ ...result, profile, pending, pending_count: pending.length, directory: '/mock/afterline' }),
      stderr: '', isStdoutTruncated: false, isStderrTruncated: false } };
  });
  on('model.complete', async (_: any, e: any) => {
    systems.push(e.system);
    const data = JSON.parse(e.prompt);
    requests.push(data);
    if (delayed || (delayedWork && data[delayedWork])) await clock.sleep(100);
    if (failModel || (failLearning && data.eligible_evidence)) return { value: { isAnswered: false, reason: 'no-text', usage: {} } };
    const answer = data.eligible_evidence ? { observations: [] } : data.patterns ? { groups: [] } : { suggestions: [
      { label: 'Run local metrics', prompt: 'Run locally and report the agreed metrics.' },
      { label: 'Review performance', prompt: 'Review the performance tradeoffs.' },
      { label: 'Explain changes', prompt: 'Explain the key changes briefly.' },
    ].map(s => ({ ...s, pattern_id: data.preferences?.[0]?.id })) };
    return { value: { isAnswered: true, text: JSON.stringify(answer), usage: { input_tokens: 10, output_tokens: 20,
      cache_read_input_tokens: 0, cache_creation_input_tokens: 0 } } };
  });
  return { clock, toasts, configured, events, learned, systems, requests, reviews, profile, getText: () => text,
    setFail: () => { failModel = true; }, failLearning: () => { failLearning = true; },
    delay: () => { delayed = true; }, delayWork: (key: string) => { delayedWork = key; },
    learnAs: (value: any) => { nextLearnedPattern = value; },
    setTranscript: (v: any[]) => { transcript = v; } };
}

async function start($: any) {
  await $.session.start({ cwd: '/test/project', surface: 'terminal', isInteractive: true });
}
async function type($: any, getText: () => string, input: string) {
  for (const c of input) {
    const text = getText();
    await $.prompt.edit({ origin: { kind: 'composer' }, text, cursor: text.length,
      start: text.length, end: text.length, inputText: c, key: { key: c } });
  }
}
async function submit($: any, text: string) {
  return $.prompt.submit({ text, origin: { kind: 'composer' }, wait: false });
}
async function complete($: any, agentId?: string) {
  await $.turn.complete({ answer: 'Feature completed; unit tests passed.', durationMs: 20,
    isAborted: false, reason: 'answer', turnId: 't1', ...(agentId ? { agentId } : {}) });
}
async function band($: any) {
  return $.ui.mount({ plugin: 'afterline', surface: 'terminal', component: 'AbovePrompt',
    props: { hasSurvey: false, isCollapsed: false, isWorking: false, maxRows: 12, bodyColumns: 80,
      scroll: { offset: 0, bodyRows: 12 }, view: {} } });
}
async function command($: any, args: string) {
  return $.command.run({ command: 'afterline', args, origin: { kind: 'composer' },
    presentation: { isFullscreen: false, columns: 80 } });
}

const pattern = (id: string, status: string, project: string | null = '/test/project') => ({
  id, status, project, scope: project ? 'project' : 'global', trigger: 'after unit tests',
  preference: 'review local metrics and performance tradeoffs', tags: ['tests'],
});

test('typed learning, real rendered buttons, edited suggestion exclusion, no automatic submit', async ($, on) => {
  const w = world(on); await start($);
  w.learnAs(pattern('p1', 'active'));
  await type($, w.getText, 'Always measure latency locally.');
  await submit($, w.getText());
  expect(w.events.filter(x => x.type === 'interaction')[0].eligible).toBe(true);
  await complete($); await w.clock.advance(1); await w.clock.settle();
  expect(w.learned).toHaveLength(1);
  const ui = await band($);
  const buttons = await ui.findAll({ type: 'Button' });
  expect(buttons).toHaveLength(3);
  expect(w.events.find(e => e.type === 'suggestions').suggestions[0].pattern_id).toBe('p1');
  await ui.press({ key: buttons[0].key });
  expect(w.getText()).toBe('Run locally and report the agreed metrics.');
  expect(w.events.filter(x => x.type === 'interaction')).toHaveLength(1);
  await type($, w.getText, ' Include p95.');
  await submit($, w.getText());
  const assisted = w.events.filter(x => x.type === 'interaction')[1];
  expect(assisted.eligible).toBe(false);
  expect(assisted.exclusion).toBe('selected_or_edited_suggestion');
  await complete($); await w.clock.advance(1);
  expect(w.learned).toHaveLength(1);
  await ui.unmount();
});

test('new typing cancels an in-flight prediction and preserves the draft', async ($, on) => {
  const w = world(on); await start($); w.delay();
  w.profile.patterns = [pattern('p1', 'active')];
  await complete($); await w.clock.advance(1);
  await type($, w.getText, 'My own next question');
  await w.clock.advance(100);
  const ui = await band($);
  expect(await ui.findAll({ type: 'Button' })).toHaveLength(0);
  expect(w.getText()).toBe('My own next question');
  await ui.unmount();
});

test('subagent turns do not show suggestions, model failures preserve normal operation', async ($, on) => {
  const w = world(on); await start($);
  w.profile.patterns = [pattern('p1', 'active')];
  await complete($, 'worker'); await w.clock.advance(1);
  expect(w.events).toHaveLength(0);
  w.setFail(); await complete($); await w.clock.advance(1);
  const ui = await band($);
  expect(await ui.findAll({ type: 'Button' })).toHaveLength(0);
  expect(await ui.find({ type: 'Text', text: /unavailable/ })).toBeDefined();
  await type($, w.getText, 'Continue with this task');
  expect((await submit($, w.getText())).text).toBe('Continue with this task');
  await ui.unmount();
});

test('history needs explicit independent-writing attestation; pause stops capture', async ($, on) => {
  const w = world(on); await start($);
  w.setTranscript([{ role: 'user', text: 'Plan first before coding', toolUses: [], uuid: 'old1' }]);
  await command($, 'history');
  expect(w.events).toHaveLength(0);
  expect((await command($, 'import 1')).text).toContain('independently-typed');
  expect(w.events).toHaveLength(0);
  await command($, 'import independently-typed 1');
  expect(w.events[0].source).toBe('user_attested_independent');
  await command($, 'pause');
  await type($, w.getText, 'Do not save this'); await submit($, w.getText());
  expect(w.events).toHaveLength(1);
});

test('a digit in the empty box fills that suggestion, never submits, and only works on an empty box', async ($, on) => {
  const w = world(on); await start($);
  w.profile.patterns = [pattern('p1', 'active')];
  await complete($); await w.clock.advance(1); await w.clock.settle();
  await type($, w.getText, '2');
  expect(w.getText()).toBe('Review the performance tradeoffs.');
  await w.clock.advance(1); await w.clock.settle();
  expect(w.events.filter(x => x.type === 'interaction')).toHaveLength(0);
  expect(w.events.filter(x => x.type === 'selection')).toHaveLength(1);
  const ui = await band($);
  expect(await ui.findAll({ type: 'Button' })).toHaveLength(0);
  await type($, w.getText, ' 3');
  expect(w.getText()).toBe('Review the performance tradeoffs. 3');
  await submit($, w.getText());
  const sent = w.events.filter(x => x.type === 'interaction')[0];
  expect(sent.eligible).toBe(false);
  expect(sent.exclusion).toBe('selected_or_edited_suggestion');
  await ui.unmount();
});

test('a digit past the shown suggestions is typed as text', async ($, on) => {
  const w = world(on); await start($);
  w.profile.patterns = [pattern('p1', 'active')];
  await command($, 'set suggestion_count 2');
  expect(w.configured).toEqual([['afterline.suggestion_count', 2]]);
  await complete($); await w.clock.advance(1); await w.clock.settle();
  expect(w.systems.at(-1)).toContain('up to 2 distinct');
  const ui = await band($);
  expect(await ui.findAll({ type: 'Button' })).toHaveLength(2);
  await type($, w.getText, '3');
  expect(w.getText()).toBe('3');
  await ui.unmount();
});

test('suggestions wait until extraction has saved an active preference', async ($, on) => {
  const w = world(on); await start($);
  await complete($); await w.clock.advance(1); await w.clock.settle();
  expect(w.requests).toHaveLength(0);
  expect((await command($, 'suggest')).text).toContain('No active preferences');

  w.learnAs(pattern('p1', 'candidate'));
  await type($, w.getText, 'Could you report local metrics?'); await submit($, w.getText());
  await complete($); await w.clock.advance(1); await w.clock.settle();
  expect(w.learned).toHaveLength(1);
  expect(w.requests.filter(r => r.latest_answer)).toHaveLength(0);
  const ui = await band($);
  expect(await ui.findAll({ type: 'Button' })).toHaveLength(0);

  w.learnAs(pattern('p1', 'active')); w.delayWork('eligible_evidence');
  await type($, w.getText, 'Please include local metrics again.'); await submit($, w.getText());
  await complete($); await w.clock.advance(1); await w.clock.settle();
  expect(w.requests.filter(r => r.latest_answer)).toHaveLength(0);
  await w.clock.advance(100); await w.clock.settle();
  expect(w.learned).toHaveLength(2);
  expect(w.requests.find(r => r.latest_answer).preferences.map((p: any) => p.id)).toEqual(['p1']);
  expect(await ui.findAll({ type: 'Button' })).toHaveLength(3);

  w.learnAs(pattern('p1', 'mixed')); w.delayWork('');
  await type($, w.getText, 'We no longer need local metrics.'); await submit($, w.getText());
  await complete($); await w.clock.advance(1); await w.clock.settle();
  expect(w.requests.filter(r => r.latest_answer)).toHaveLength(1);
  expect(await ui.findAll({ type: 'Button' })).toHaveLength(0);
  await ui.unmount();
});

test('an unrelated active preference cannot trigger automatic or manual suggestions', async ($, on) => {
  const w = world(on); await start($);
  w.profile.patterns = [{ ...pattern('p1', 'active'), trigger: 'before deployment',
    preference: 'verify canary metrics', tags: ['canary'] }];
  await complete($); await w.clock.advance(1); await w.clock.settle();
  await command($, 'suggest'); await w.clock.advance(1); await w.clock.settle();
  expect(w.requests).toHaveLength(0);
});

test('learning can revisit conflicts and a failed extraction does not offer speculative replies', async ($, on) => {
  const w = world(on); await start($);
  w.profile.patterns = [pattern('active', 'active'), pattern('mixed', 'mixed'),
    pattern('retired', 'retired'), pattern('merged', 'merged'),
    pattern('other', 'active', '/other')];
  w.delayWork('eligible_evidence'); w.failLearning();
  await type($, w.getText, 'Please review the plan first.');
  await submit($, w.getText());
  await complete($); await w.clock.advance(1); await w.clock.settle();
  const extraction = w.requests.find(r => r.eligible_evidence);
  expect(extraction.existing_patterns.map((p: any) => p.id)).toEqual(['active', 'mixed', 'retired', 'merged']);
  expect(w.requests.filter(r => r.latest_answer)).toHaveLength(0);
  const ui = await band($);
  expect(await ui.findAll({ type: 'Button' })).toHaveLength(0);
  await w.clock.advance(100); await w.clock.settle();
  expect(await ui.findAll({ type: 'Button' })).toHaveLength(0);
  expect(w.learned).toHaveLength(0);
  await ui.unmount();
});

test('grouping is opt-in and an empty automatic review does not repeat', async ($, on) => {
  const w = world(on); await start($);
  w.profile.patterns = [pattern('p1', 'active'), pattern('p2', 'candidate')];
  w.profile.stats.unreviewed_patterns.projects = { '/test/project': 2 };
  await complete($); await w.clock.advance(1); await w.clock.settle();
  expect(w.requests.filter(r => r.patterns)).toHaveLength(0);
  await command($, 'set consolidate_every 2');
  await complete($); await w.clock.advance(1); await w.clock.settle();
  expect(w.reviews).toHaveLength(1);
  expect(w.reviews[0].project).toBe('/test/project');
  await complete($); await w.clock.advance(1); await w.clock.settle();
  expect(w.requests.filter(r => r.patterns)).toHaveLength(1);
});

test('pause discards a running grouping result and stops the next scope even after resume', async ($, on) => {
  const w = world(on); await start($);
  w.profile.patterns = [pattern('p1', 'active'), pattern('p2', 'active'),
    pattern('g1', 'active', null), pattern('g2', 'active', null)];
  w.delayWork('patterns');
  await command($, 'consolidate'); await w.clock.advance(1); await w.clock.settle();
  expect(w.requests.filter(r => r.patterns)).toHaveLength(1);
  await command($, 'pause');
  await command($, 'resume');
  await w.clock.advance(100); await w.clock.settle();
  expect(w.reviews).toHaveLength(0);
  expect(w.requests.filter(r => r.patterns)).toHaveLength(1);
});

test("Claude Code's own suggestion shows unless Afterline's cards are up, and taking it never teaches", async ($, on) => {
  on('prompt.suggest', () => ({ isShown: true }));
  const w = world(on); await start($);
  expect((await $.prompt.suggest({ text: 'Run the tests' })).isShown).toBe(true);
  // Submitting the suggestion as shown, with no edit seen, is excluded.
  await submit($, 'Run the tests');
  expect(w.events.filter(x => x.type === 'interaction')[0].eligible).toBe(false);
  // Typing a reply that starts with the shown suggestion is excluded as an acceptance.
  expect((await $.prompt.suggest({ text: 'Run the tests' })).isShown).toBe(true);
  await type($, w.getText, 'Run the tests and report p95.');
  await submit($, w.getText());
  const accepted = w.events.filter(x => x.type === 'interaction')[1];
  expect(accepted.eligible).toBe(false);
  expect(accepted.exclusion).toBe('completion_acceptance');
  // A typed reply after an unrelated suggestion still teaches.
  expect((await $.prompt.suggest({ text: 'Commit the change' })).isShown).toBe(true);
  await type($, w.getText, 'Always measure latency locally.');
  await submit($, w.getText());
  expect(w.events.filter(x => x.type === 'interaction')[2].eligible).toBe(true);
  // With Afterline's cards on screen, the built-in suggestion is held back.
  w.profile.patterns = [pattern('p1', 'active')];
  await complete($); await w.clock.advance(1); await w.clock.settle();
  expect((await (await band($)).findAll({ type: 'Button' })).length).toBe(3);
  expect((await $.prompt.suggest({ text: 'Run the tests' })).isShown).toBe(false);
});

test('/config values reach the mod: suggestion count, guidance and model', { options: { suggestion_count: 1, guide: false, model: 'sonnet' } }, async ($, on) => {
  const w = world(on); await start($);
  w.profile.patterns = [pattern('p1', 'active')];
  await type($, w.getText, 'Review local metrics after unit tests.');
  const sent: any = await submit($, w.getText());
  expect(sent.context ?? []).toHaveLength(0);
  await complete($); await w.clock.advance(1); await w.clock.settle();
  expect(w.systems.at(-1)).toContain('up to 1 distinct');
  expect(await (await band($)).findAll({ type: 'Button' })).toHaveLength(1);
  const status = await command($, 'status');
  expect(status.text).toContain('guide off; model sonnet');
  await command($, 'guide on');
  expect(w.configured).toEqual([['afterline.guide', true]]);
});

test('a newly active preference is announced once, with how to undo it', async ($, on) => {
  const w = world(on); await start($);
  // A candidate is not announced: it is not used yet.
  w.learnAs(pattern('p1', 'candidate'));
  await type($, w.getText, 'Measure latency locally.');
  await submit($, w.getText());
  await complete($); await w.clock.advance(1); await w.clock.settle();
  expect(w.toasts).toHaveLength(0);
  w.learnAs(pattern('p1', 'active'));
  await type($, w.getText, 'Again, measure latency locally.');
  await submit($, w.getText());
  await complete($); await w.clock.advance(1); await w.clock.settle();
  expect(w.toasts).toHaveLength(1);
  expect(w.toasts[0]).toContain('after unit tests: review local metrics');
  expect(w.toasts[0]).toContain('/afterline forget p1');
  // Further support for a preference already in use says nothing.
  w.learnAs(pattern('p1', 'active'));
  await type($, w.getText, 'Measure latency once more.');
  await submit($, w.getText());
  await complete($); await w.clock.advance(1); await w.clock.settle();
  expect(w.toasts).toHaveLength(1);
});
