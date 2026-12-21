import { Agent } from './agent.js';
import { MODELS, Solver, explain } from './solver.js';
import { KEY_PAGE, cleanKey, masked } from './keys.js';
import { getLang, setLang, t } from './i18n.js';

const $ = (id) => document.getElementById(id);
const tabId = Number(new URLSearchParams(location.search).get('tab'));
let agent = null;
let run = null;  // the current or last run, kept so closing the panel doesn't lose it

const node = (tag, text, cls) => Object.assign(document.createElement(tag), { textContent: text, className: cls || '' });

// --- language ----------------------------------------------------------
function applyLang(choice) {
  const lang = setLang(choice);
  document.documentElement.lang = lang;
  document.documentElement.dir = lang === 'ar' ? 'rtl' : 'ltr';
  for (const el of document.querySelectorAll('[data-i18n]')) el.textContent = t(el.dataset.i18n);
  for (const el of document.querySelectorAll('[data-i18n-html]')) el.innerHTML = t(el.dataset.i18nHtml);  // our own text only
  for (const el of document.querySelectorAll('[data-i18n-placeholder]')) el.placeholder = t(el.dataset.i18nPlaceholder);
  for (const el of document.querySelectorAll('[data-i18n-aria]')) el.setAttribute('aria-label', t(el.dataset.i18nAria));
}

// --- answers and the run summary -----------------------------------------
function renderCard(item) {
  const card = node('article', '', item.ok ? '' : 'failed');
  card.append(node('p', item.question, 'q'), node('p', item.answer, 'a'),
    node('p', t('card.sure', { p: Math.round(item.confidence * 100), why: item.reasoning }), 'why'));
  if (!item.ok) card.append(node('p', t('card.unconfirmed', { note: item.note }), 'why'));
  for (const s of item.sources.slice(0, 4)) {
    if (!/^https?:/.test(s.url)) continue;
    const a = node('a', s.title || s.url);
    Object.assign(a, { href: s.url, target: '_blank', rel: 'noreferrer' });
    card.append(a);
  }
  $('log').append(card);
  return card;
}

// A status that waits on Google gets a seconds counter, so a long wait doesn't look frozen.
let ticker = null;
function setStatus(text, timed = false) {
  clearInterval(ticker);
  ticker = null;
  $('status').textContent = text;
  if (!timed) return;
  const began = Date.now();
  ticker = setInterval(() => {
    const s = Math.floor((Date.now() - began) / 1000);
    if (s >= 3) $('status').textContent = `${text} · ${t('status.secs', { s })}`;
  }, 1000);
}

function say(kind, data) {
  if (kind === 'busy') { setStatus(data, true); return; }
  if (kind === 'status' || kind === 'note') { setStatus(data); return; }
  const item = { question: data.question, answer: data.answer, confidence: data.confidence, reasoning: data.reasoning,
    ok: data.ok, note: data.note || '', sources: data.sources.filter(s => /^https?:/.test(s.url)).slice(0, 4) };
  // Coming back to a page, Gemini reports questions it already answered; keep one card per question, the latest.
  const key = (q) => String(q).toLowerCase().replace(/\W+/g, ' ').trim();
  const at = run ? run.items.findIndex(i => key(i.question) === key(item.question)) : -1;
  if (at >= 0 && run.items[at].ok && !item.ok) return;  // a failed repeat doesn't undo an answer that worked
  const card = renderCard(item);
  if (at >= 0 && cards[at]) {
    cards[at].replaceWith(card);
    cards[at] = card;
    run.items[at] = item;
  } else {
    run?.items.push(item);
    cards.push(card);
  }
  card.scrollIntoView({ block: 'end' });
}
let cards = [];  // the log's card for each run.items entry

const when = (ms) => new Date(ms).toLocaleString(getLang() === 'ar' ? 'ar-EG' : 'en-GB', { dateStyle: 'medium', timeStyle: 'short' });

function showSummary() {
  $('summary').hidden = !run || agent !== null;
  if (!run) return;
  $('summary-label').textContent = t('summary.last', { when: when(run.when) });
  $('summary-msg').textContent = '';
  $('count').textContent = agent ? '' : t('count', { n: run.items.filter(i => i.ok).length });
}

function summaryText(r) {
  const lines = [t('summary.heading', { when: when(r.when) }), t('summary.page', { title: r.title, url: r.url }),
    t('summary.result', { result: r.result }), ''];
  if (!r.items.length) lines.push(t('summary.none'));
  r.items.forEach((it, n) => {
    lines.push(`${n + 1}. ${it.question}`, `   ${t('summary.answer', { answer: it.answer })}`,
      `   ${t('summary.sure', { p: Math.round(it.confidence * 100) })}`, `   ${t('summary.why', { why: it.reasoning })}`);
    if (!it.ok) lines.push(`   ${t('card.unconfirmed', { note: it.note })}`);
    if (it.sources.length) lines.push(`   ${t('summary.sources')}`, ...it.sources.map(s => `   - ${s.title}: ${s.url}`));
    lines.push('');
  });
  return lines.join('\n');
}

async function copySummary() {
  await navigator.clipboard.writeText(summaryText(run));
  $('summary-msg').textContent = t('summary.copied');
}

function saveSummary() {
  const stamp = new Date(run.when).toISOString().slice(0, 16).replace(/[:T]/g, '-');
  const a = Object.assign(document.createElement('a'), {
    href: URL.createObjectURL(new Blob(['\ufeff' + summaryText(run)], { type: 'text/plain;charset=utf-8' })),
    download: `quizpilot-${stamp}.txt`,
  });
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
  $('summary-msg').textContent = t('summary.saved');
}

function confirmFinal(label, signal) {
  if ($('auto').checked) return Promise.resolve(true);
  $('status').textContent = t('status.waiting');
  $('ask-text').textContent = t('ask.text', { label });
  $('ask').hidden = false;
  return new Promise((done) => {
    const end = (v) => { $('ask').hidden = true; done(v); };
    $('yes').onclick = () => end(true);
    $('no').onclick = () => end(false);
    signal.addEventListener('abort', () => end(false), { once: true });
  });
}

// First run, or a key that stopped working: the setup steps replace the main view until a key passes the check.
function showSetup(on, { message = '', cancel = false } = {}) {
  $('setup').hidden = !on;
  $('main').hidden = on;
  $('gear').hidden = on;
  $('settings').open = false;
  $('cancel-setup').hidden = !cancel;
  setKeyMsg(message, 'bad');
  if (on) $('key').focus();
}

function setKeyMsg(text, cls = '') {
  $('key-msg').textContent = text;
  $('key-msg').className = text ? cls : '';
}

let checking = false;
const READY_MS = SOLVER_OPTIONS.baseURL ? 300 : 1800;

async function checkKey() {
  if (checking) return;
  const { key, problem } = cleanKey($('key').value);
  if (problem) { setKeyMsg(problem, 'bad'); return; }
  checking = true;
  $('check-key').disabled = true;
  setKeyMsg(t('setup.checking'));
  try {
    const model = await new Solver(key, SOLVER_OPTIONS).check();
    await chrome.storage.local.set({ apiKey: key, model });
    $('key').value = '';
    setKeyMsg(t('setup.ready'), 'good');
    await refreshSettings();
    await new Promise(ok => setTimeout(ok, READY_MS));  // let the confirmation be read before the screen changes
    showSetup(false);
    $('status').textContent = t('status.allSet');
  } catch (e) {
    setKeyMsg(explain(e), 'bad');
  } finally {
    checking = false;
    $('check-key').disabled = false;
  }
}

async function refreshSettings() {
  const { apiKey } = await chrome.storage.local.get('apiKey');
  $('key-state').textContent = apiKey ? t('settings.keyOn', { end: masked(apiKey) }) : t('settings.keyOff');
}

async function start() {
  if (agent) return;
  const { apiKey, model, search = true } = await chrome.storage.local.get(['apiKey', 'model', 'search']);
  if (!apiKey) { showSetup(true); return; }
  const tab = await chrome.tabs.get(tabId).catch(() => ({}));
  $('log').replaceChildren();
  cards = [];
  $('count').textContent = '';
  $('start').hidden = true; $('stop').hidden = false;
  $('status').textContent = t('status.reading');
  const solver = new Solver(apiKey, { ...SOLVER_OPTIONS, ...(MODELS.includes(model) ? { model } : {}) });
  solver.onWait = (s) => setStatus(t('status.busy', { s }));
  agent = new Agent({ tabId, solver, say, confirmFinal, search });
  run = { when: Date.now(), title: tab.title || '', url: tab.url || '', result: '', items: [] };
  showSummary();
  try { setStatus(t('status.done', { result: await agent.run() })); }
  catch (e) {
    setStatus(explain(e));
    if (e.kind === 'key') showSetup(true, { message: explain(e), cancel: true });
  }
  if (solver.model !== model) await chrome.storage.local.set({ model: solver.model });
  run.result = $('status').textContent;
  await chrome.storage.local.set({ lastRun: run });
  agent = null;
  showSummary();
  $('start').hidden = false; $('stop').hidden = true;
}

$('start').onclick = start;
$('gear').onclick = () => { $('settings').open = !$('settings').open; };
$('stop').onclick = () => { agent?.stop(); setStatus(t('status.stopping')); };
$('copy').onclick = copySummary;
$('save-summary').onclick = saveSummary;
$('search').onchange = () => chrome.storage.local.set({ search: $('search').checked });
$('lang').onchange = async () => {
  await chrome.storage.local.set({ lang: $('lang').value });
  applyLang($('lang').value);
  await refreshSettings();
  showSummary();
};
$('get-key').onclick = () => chrome.tabs.create({ url: KEY_PAGE });
$('check-key').onclick = checkKey;
$('key').addEventListener('paste', () => setTimeout(checkKey, 0));
$('key').addEventListener('input', () => setKeyMsg(''));
$('key').addEventListener('keydown', (e) => { if (e.key === 'Enter') checkKey(); });
$('change-key').onclick = () => showSetup(true, { cancel: true });
$('cancel-setup').onclick = () => showSetup(false);
$('remove-key').onclick = async () => {
  await chrome.storage.local.remove(['apiKey', 'model']);
  await refreshSettings();
  showSetup(true);
};

const saved = await chrome.storage.local.get(['apiKey', 'lang', 'search', 'lastRun']);
$('lang').value = saved.lang || 'auto';
$('search').checked = saved.search !== false;
applyLang(saved.lang);
await refreshSettings();
if (saved.lastRun?.when) { run = saved.lastRun; cards = run.items.map(renderCard); $('status').textContent = run.result; showSummary(); }
showSetup(!saved.apiKey);
