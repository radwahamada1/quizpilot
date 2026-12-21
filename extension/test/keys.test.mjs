import { test } from 'node:test';
import assert from 'node:assert/strict';
import { cleanKey, apiProblem, masked } from '../src/keys.js';

const GOOD = 'AIzaSyA1234567890abcdefghijklmnopqrstuv';  // 39 characters, like Google's keys

test('a clean key passes untouched', () => assert.deepEqual(cleanKey(GOOD), { key: GOOD, problem: null }));

test('what comes along when copying is removed', () => {
  for (const raw of [` ${GOOD} `, `"${GOOD}"`, `'${GOOD}'`, `“${GOOD}”`, `\`${GOOD}\``, `${GOOD}\n`, `AIzaSyA12345678\n90abcdefghijklmnopqrstuv`,
    `GEMINI_API_KEY=${GOOD}`, `GOOGLE_API_KEY="${GOOD}";`, `API key: ${GOOD}`, `key = ${GOOD}`])
    assert.deepEqual(cleanKey(raw), { key: GOOD, problem: null }, JSON.stringify(raw));
});

test('mistakes get a plain explanation', () => {
  assert.match(cleanKey('').problem, /Paste your key/);
  assert.match(cleanKey('   \n ').problem, /Paste your key/);
  assert.match(cleanKey('sk-ant-api03-abc').problem, /Claude key/);
  assert.match(cleanKey('sk-proj-abc123').problem, /OpenAI/);
  assert.match(cleanKey('AIzaSyA123').problem, /cut off/);
});

test('unfamiliar shapes are left for Google to judge', () => assert.equal(cleanKey('AQ.Ab8RN6something-new').problem, null));

test('Google errors become advice', () => {
  const kind = (s, m) => apiProblem(s, m).kind;
  assert.equal(kind(400, 'API key not valid. Please pass a valid API key.'), 'key');
  assert.equal(kind(400, 'API key expired. Please renew the API key.'), 'key');
  assert.equal(kind(403, 'Your API key was reported as leaked. Please use another API key.'), 'key');
  assert.equal(kind(403, 'Generative Language API has not been used in project 123 before or it is disabled.'), 'key');
  assert.equal(kind(403, 'Permission denied on the service.'), 'key');
  assert.equal(kind(400, 'User location is not supported for the API use.'), 'region');
  assert.equal(kind(429, 'Resource has been exhausted (e.g. check quota).'), 'limit');
  assert.equal(kind(503, 'The model is overloaded.'), 'net');
  assert.equal(kind(0, 'Failed to fetch'), 'net');
  assert.match(apiProblem(-1).text, /too long/);
  assert.match(apiProblem(400, 'Invalid JSON payload').text, /error \(400\): Invalid JSON payload/);
  for (const s of [0, -1, 400, 401, 403, 429, 500]) assert.doesNotMatch(apiProblem(s, 'x').text, /undefined/);
});

test('settings show only the end of the key', () => assert.equal(masked(GOOD), '…stuv'));

import { findRestriction } from '../src/rules.js';
import { t, setLang, missingKeys } from '../src/i18n.js';

test('Arabic exam and no-AI notices are caught', () => {
  const page = (text, title = 'تدريب') => findRestriction({ url: 'https://x.org/quiz', title, headings: '', text });
  for (const s of ['يُمنع استخدام الذكاء الاصطناعي في هذا الاختبار', 'الذكاء الاصطناعي غير مسموح', 'أجب بدون استخدام الذكاء الاصطناعي',
    'هذا اختبار مراقب', 'تُحتسب هذه الدرجة في التقييم النهائي', 'ميثاق الشرف الأكاديمي', 'أنا لست روبوتًا'])
    assert.ok(page(s), s);
  assert.ok(page('', 'الامتحان النهائي'));
  assert.equal(page('ما عاصمة أستراليا؟ اختر الإجابة الصحيحة.'), null);
});

test('every message exists in Arabic', () => assert.deepEqual(missingKeys(), []));

test('messages switch language and fill in values', () => {
  setLang('ar');
  assert.equal(t('count', { n: 3 }), 'تمت الإجابة عن 3');
  setLang('en');
  assert.equal(t('count', { n: 3 }), '3 answered');
  assert.equal(setLang('fr'), 'en');
});

import { controlRule } from '../src/rules.js';

test('buttons that wipe answers are never pressed', () => {
  for (const l of ['Clear form', 'Clear all answers', 'Reset', 'Reset form', 'Start over']) assert.equal(controlRule(l, 'button'), 'forbidden', l);
  assert.equal(controlRule('Clear my choice', 'link'), 'ok');  // Moodle's per-question clear is harmless
  assert.equal(controlRule('Next', 'button'), 'ok');
});

import { Solver, explain } from '../src/solver.js';

const reply = (status, body) => ({ ok: status === 200, status, json: async () => body });
const decision = { status: 'navigate', question: '', reasoning: '', answer: '', confidence: 1, needs_search: false, restriction_notice: null, actions: [] };
const done = reply(200, { status: 'completed', steps: [{ type: 'model_output', content: [{ type: 'text', text: JSON.stringify(decision) }] }] });
const obs = { image: 'x', title: 't', text: 'p', controls: [], canScroll: false };

test('a busy Google is retried, and the panel is told how long it waits', async () => {
  const replies = [reply(429, [{ error: { message: 'Resource has been exhausted' } }]), done], waits = [], bodies = [];
  globalThis.fetch = async (url, init) => { bodies.push(JSON.parse(init.body)); return replies.shift(); };
  const s = new Solver('k', { backoffMs: 10 });
  s.onWait = (secs) => waits.push(secs);
  await s.decide(obs, [], null);
  assert.deepEqual(waits, [1]);
  assert.equal(bodies[0].generation_config.thinking_level, 'low');
});

test('the second, careful look thinks harder', async () => {
  let body;
  globalThis.fetch = async (url, init) => { body = JSON.parse(init.body); return done; };
  await new Solver('k').decide(obs, [], 'notes', undefined, 'medium');
  assert.equal(body.generation_config.thinking_level, 'medium');
});

test('a stuck Google is given up on after two timeouts, not three', async () => {
  let calls = 0;
  globalThis.fetch = (url, init) => { calls++; return new Promise((_, no) => init.signal.addEventListener('abort', () => no(init.signal.reason))); };
  const s = new Solver('k', { timeoutMs: 30, maxRetries: 5 });
  await assert.rejects(s.decide(obs, [], null), /too long/);
  assert.equal(calls, 2);
});

test('a model that keeps failing on Google\'s side hands over to the fallback, and the reason is shown', async () => {
  const models = [];
  globalThis.fetch = async (url, init) => {
    const b = JSON.parse(init.body); models.push(b.model);
    return b.model === 'gemini-3.5-flash-lite' ? reply(500, { error: { message: 'Internal error encountered.' } }) : done;
  };
  const s = new Solver('k', { backoffMs: 1 });
  await s.decide(obs, [], null);
  assert.deepEqual(models, ['gemini-3.5-flash-lite', 'gemini-3.5-flash-lite', 'gemini-3.5-flash-lite', 'gemini-3.1-flash-lite']);
  globalThis.fetch = async () => reply(503, { error: { message: 'The model is overloaded.' } });
  const e = await new Solver('k', { backoffMs: 1 }).decide(obs, [], null).catch(e => e);
  assert.match(explain(e), /Google said \(503\): The model is overloaded/);
});
