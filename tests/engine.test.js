// ForgePilot engine tests (mobile and web). Author: Aryanmouli Cherupalli.
const test = require('node:test');
const assert = require('node:assert');
const { blankState, handle } = require('../lib/engine');

const NOW = new Date(2026, 11, 21, 9, 30, 0); // Monday Dec 21 2026
const run = (state, command, options) => handle(state, command, { now: NOW, mode: 'demo', ...(options || {}) });

test('explain python snippet', () => {
  const state = blankState();
  const result = run(state, 'explain: import os\n\ndef greet(name):\n    for i in range(3):\n        print(name)\n    return name');
  assert.match(result.reply, /Language looks like: python/);
  assert.match(result.reply, /greet/);
  assert.strictEqual(state.stats.explains, 1);
});

test('review flags secret and never echoes it', () => {
  const secret = 'sk-live-1234567890abcdef';
  const result = run(blankState(), `review: api_key = '${secret}'\ntry:\n    risky()\nexcept:\n    pass`);
  assert.match(result.reply, /critical/);
  assert.match(result.reply, /bare except/);
  assert.ok(!result.reply.includes(secret));
});

test('review clean code scores 100', () => {
  const result = run(blankState(), 'review: def add(a, b):\n    return a + b');
  assert.match(result.reply, /Score: 100\/100/);
});

test('debug KeyError and unknown honesty', () => {
  assert.match(run(blankState(), "debug: KeyError: 'email'").reply, /\.get/);
  assert.match(run(blankState(), 'debug: SomethingWeird happened').reply, /will not invent/);
});

test('complexity nested loops is O(n^2)', () => {
  const result = run(blankState(), 'complexity: for i in items:\n    for j in items:\n        print(i, j)');
  assert.match(result.reply, /O\(n\^2\)/);
});

test('generate uses remembered language', () => {
  const state = blankState();
  assert.match(run(state, 'write a function to validate email').reply, /def validate_email/);
  run(state, 'remember my language is javascript');
  assert.match(run(state, 'write a function to validate email').reply, /function validateEmail/);
});

test('generate unknown is labelled skeleton', () => {
  assert.match(run(blankState(), 'write a function to teleport the database').reply, /skeleton/);
});

test('tests for a signature', () => {
  const result = run(blankState(), 'tests for: def add(a, b):');
  assert.match(result.reply, /test_add_happy_path/);
  assert.match(result.reply, /error_case/);
});

test('git undo keep changes', () => {
  const result = run(blankState(), 'git undo last commit keep changes');
  assert.match(result.reply, /git reset --soft HEAD~1/);
  assert.match(result.reply, /never runs git/);
});

test('destructive git gated until approval', () => {
  const state = blankState();
  const result = run(state, 'git force push');
  assert.match(result.reply, /approval inbox/);
  assert.ok(!result.reply.includes('git push'));
  const id = state.approvals[0].id;
  assert.ok(!run(state, 'approvals').reply.includes('git push'));
  assert.match(run(state, `approve ${id}`).reply, /git push --force-with-lease/);
});

test('approval expiry after 48 hours', () => {
  const state = blankState();
  run(state, 'git force push');
  const later = new Date(NOW.getTime() + 49 * 3600 * 1000);
  assert.match(run(state, 'approvals', { now: later }).reply, /empty/);
  assert.strictEqual(state.approvals[0].status, 'expired');
});

test('regex email verified by running', () => {
  const result = run(blankState(), 'regex for email');
  assert.match(result.reply, /ada@example\.com -> true/);
  assert.match(result.reply, /Verified: true/);
});

test('memory clear, reminder, follow up, briefing', () => {
  const state = blankState();
  run(state, 'remember my editor is VS Code');
  assert.match(run(state, 'what do you remember').reply, /editor: VS Code/);
  run(state, 'forget everything');
  assert.deepStrictEqual(state.preferences, {});
  run(state, 'remind me tomorrow to review the pull request');
  assert.strictEqual(state.reminders[0].due, '2026-12-22');
  run(state, 'follow up on the API refactor');
  assert.match(run(state, 'briefing').reply, /Open follow ups: 1/);
  run(state, `resolve follow up ${state.followups[0].id}`);
  assert.match(run(state, 'follow ups').reply, /No open follow ups/);
});

test('demo mode never invents', () => {
  const result = run(blankState(), 'what is the best database in the world');
  assert.strictEqual(result.mode, 'demo');
  assert.match(result.reply, /will not invent/);
});
