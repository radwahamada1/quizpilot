// The loop: observe, decide, act, verify, repeat. Runs in the side panel against one tab.
import { Halt, controlRule, findRestriction } from './rules.js';
import { note, t } from './i18n.js';

const sleep = (ms) => new Promise(r => setTimeout(r, ms));

export class Agent {
  constructor({ tabId, solver, say, confirmFinal, maxSteps = 200, verifyMs = 5000, search = true }) {
    Object.assign(this, { tabId, solver, say, confirmFinal, maxSteps, verifyMs, search });
    this.abort = new AbortController();
    this.history = [];
    this.answered = [];
    this.warned = new Set();
  }

  stop() { this.abort.abort(); }
  alive() { if (this.abort.signal.aborted) throw new Halt(t('halt.stopped')); }

  // --- page access --------------------------------------------------------
  async tab() {
    this.alive();
    const tb = await chrome.tabs.get(this.tabId).catch(() => { throw new Halt(t('halt.tabClosed')); });
    if (!tb.url || new URL(tb.url).origin !== this.origin) throw new Halt(t('halt.leftSite'));
    return tb;
  }

  /** Call a page.js method in the main frame, or in every readable frame. */
  async call(method, args = [], frameIds) {
    const target = frameIds ? { tabId: this.tabId, frameIds } : { tabId: this.tabId, allFrames: true };
    await chrome.scripting.executeScript({ target, files: ['page.js'] });
    const out = await chrome.scripting.executeScript({ target, args: [method, args], func: (m, a) => globalThis.__rtask[m](...a) });
    return out.filter(r => r.result !== undefined && r.result !== null).sort((a, b) => a.frameId - b.frameId);
  }

  /** Reads all frames and runs the permission check on them. Throws Halt on any restriction. */
  async gate(method) {
    await this.tab();
    const frames = await this.call(method);
    if (!frames.some(f => f.frameId === 0)) throw new Error('page not readable yet');
    for (const { result: f } of frames) {
      if (f.url.startsWith('http') && new URL(f.url).origin !== this.origin) continue;
      const found = findRestriction({ ...f, url: f.url.startsWith('http') ? f.url : this.origin });
      if (found) throw new Halt(t('halt.restriction', { found }));
    }
    return frames;
  }

  /** Wait until two reads agree instead of sleeping a fixed time. */
  async settle() {
    const end = Date.now() + 6000;
    for (let last = null; ;) {
      let sig = null;
      try {
        const f = await this.gate('look');
        if (f[0].result.ready) sig = f.map(x => x.result.signature).join('\n');
      } catch (e) {
        if (e instanceof Halt || Date.now() > end) throw e;  // otherwise it is mid-navigation
      }
      if (sig !== null && (sig === last || Date.now() > end)) return;
      last = sig;
      await sleep(200);
    }
  }

  async observe() {
    await this.settle();
    const frames = await this.gate('read');
    this.map = [];  // control number -> frame and index
    const controls = [];
    for (const { frameId, result } of frames) {
      const first = controls.length + 1;
      result.controls.forEach((c, i) => { this.map.push({ frameId, i }); controls.push({ ...c, id: first + i }); });
      await this.call('mark', [first], [frameId]);
    }
    let image;
    try { image = await this.capture(); } finally { await this.call('unmark').catch(() => {}); }
    const main = frames[0].result;
    return { url: main.url, title: main.title, text: frames.map(f => f.result.text).join('\n'), controls, image,
      canScroll: main.canScroll, canScrollUp: main.canScrollUp, unanswered: frames.flatMap(f => f.result.unanswered || []) };
  }

  /** The screenshot shows whichever tab is in front, so only take it while that is the quiz. */
  async capture() {
    for (let told = false; ;) {
      const before = await this.tab();
      if (before.active) {
        const url = await chrome.tabs.captureVisibleTab(before.windowId, { format: 'jpeg', quality: 85 });
        if ((await this.tab()).active) return url.slice(url.indexOf(',') + 1);
      }
      if (!told) { this.say('note', t('status.paused')); told = true; }
      await sleep(700);
    }
  }

  // --- main loop ----------------------------------------------------------
  async run() {
    const tb = await chrome.tabs.get(this.tabId);
    if (!/^https:|^http:\/\/(127\.0\.0\.1|localhost)(:|\/)/.test(tb.url || '')) throw new Halt(t('halt.cantRun'));
    this.origin = new URL(tb.url).origin;
    let stalls = 0;
    for (let step = 1; step <= this.maxSteps; step++) {
      const obs = await this.observe();
      const n = { n: this.answered.length + 1 };
      this.say('busy', t('status.thinkingQ', n));
      let d = await this.solver.decide(obs, this.history, null, this.abort.signal), sources = [];
      const unsure = Math.min(d.confidence, ...(d.more || []).map(m => m.confidence));
      if (!d.restriction_notice && d.status === 'question' && (d.needs_search || unsure < 0.75)) {
        let notes = null;
        if (this.search) {
          this.say('busy', t('status.searchingQ', n));
          const r = await this.solver.research(obs, d.question, this.abort.signal);
          sources = r.sources;
          notes = r.notes;
        }
        this.say('busy', t('status.recheckQ', n));
        d = await this.solver.decide(obs, this.history, notes, this.abort.signal, 'medium');
      }
      if (d.restriction_notice) throw new Halt(t('halt.restriction', { found: d.restriction_notice }));
      if (d.status === 'complete') return d.reasoning;
      if (d.status === 'blocked') throw new Halt(t('halt.stuck', { why: d.reasoning }));

      const { ok, notes } = await this.perform(obs, d);
      this.history.push(`${step}. ${d.question || 'navigation'} -> ${d.answer || '-'}: ${notes.map(n => n.en).join('; ')}`);
      if (d.status === 'question') {
        for (const [k, q] of [d, ...(d.more || [])].entries()) {
          if (!q.question) continue;
          if (ok) this.answered.push(q.question);
          this.say('answer', { question: q.question, answer: q.answer, confidence: q.confidence, reasoning: q.reasoning,
            sources: k ? [] : sources, ok, note: notes.at(-1)?.text });
        }
      }
      stalls = ok ? 0 : stalls + 1;
      if (stalls >= 3) throw new Halt(t('halt.stalls', { note: notes.at(-1)?.text }));
    }
    throw new Halt(t('halt.limit', { n: this.maxSteps }));
  }

  async perform(obs, d) {
    if (!d.actions.length) return { ok: false, notes: [note('note.noAction')] };
    const notes = [];
    for (const [n, a] of d.actions.entries()) {
      const r = await this.act(obs, a);
      notes.push(r.note);
      if (!r.ok) return { ok: false, notes };
      if (r.moved && n + 1 < d.actions.length) { notes.push(note('note.dropped')); break; }
    }
    return { ok: true, notes };
  }

  async act(obs, a) {
    await this.gate('look');  // the page may have changed while Gemini was thinking
    if (a.kind === 'scroll') {
      const at = a.element ? this.map[a.element - 1] : null;
      if (a.element && !at) return { ok: false, note: note('note.missing', { n: a.element }) };
      const dir = ['up', 'top'].includes(a.direction) ? a.direction : 'down';
      const ok = (await this.call('scroll', [dir, at ? at.i : null], [at ? at.frameId : 0]))[0]?.result === true;
      return { ok, note: note(ok ? (at ? 'note.scrolledTo' : `note.scrolled_${dir}`) : 'note.noScroll') };
    }
    const el = obs.controls[a.element - 1], at = this.map[a.element - 1];
    if (!el) return { ok: false, note: note('note.missing', { n: a.element }) };
    const name = el.label ? `"${el.label}"` : t('note.control', { n: el.id });
    const state = async () => (await this.call('state', [at.i], [at.frameId]))[0]?.result;
    const now = await state();
    if (!now || now.role !== el.role || now.label !== el.label) return { ok: false, note: note('note.changed', { name }) };

    const rule = controlRule(el.label, el.role, a.is_final_submission);
    if (rule === 'forbidden') throw new Halt(t('halt.never', { name }));
    if (now.href.startsWith('http') && new URL(now.href).origin !== this.origin) throw new Halt(t('halt.otherSite', { name }));
    if (rule === 'final') {
      // On a long page a question further up or down may still be blank; go back to it instead of handing in.
      const blank = (await this.call('unanswered')).flatMap(f => f.result);
      const key = blank.join('\n');  // asked once per set: an optional question may be left blank on purpose
      if (blank.length && !this.warned.has(key)) {
        this.warned.add(key);
        return { ok: false, note: note('note.unanswered', { list: blank.slice(0, 5).join(' | ') }) };
      }
      const yes = await this.confirmFinal(el.label || 'Submit', this.abort.signal);
      this.alive();
      if (!yes) throw new Halt(t('halt.beforeFinal', { name }));
      await this.gate('look');
    }

    const toggle = ['radio', 'checkbox', 'option'].includes(el.role) && now.checked !== null;
    let want = null;
    const norm = (s) => String(s || '').toLowerCase().normalize('NFKC').replace(/[\s\u00a0'"`.,:;!?()\[\]-]+/g, '');
    if (a.kind === 'select' && el.role !== 'select') {
      // A custom dropdown: page.js opens it and clicks the matching option, then reports whether it took.
      if (!a.value) return { ok: false, note: note('note.notOption', { value: '', name }) };
      const r = await this.call('act', [at.i, 'select', a.value], [at.frameId]);
      const ok = r[0]?.result === true;
      return { ok, note: note(ok ? 'note.verified' : 'note.notOption', { value: a.value, name }) };
    }
    if (a.kind === 'select') {
      const match = el.options.find(o => norm(o) === norm(a.value));
      if (match) a = { ...a, value: match };
      if (!match) return { ok: false, note: note('note.notOption', { value: a.value, name }) };
      want = (s) => s.value === a.value;
    } else if (a.kind === 'type') {
      if (el.role !== 'text' || a.value === null) return { ok: false, note: note('note.noText', { name }) };
      want = (s) => s.value.trim() === a.value.trim();
    } else if (toggle) {
      const target = a.kind === 'click';
      if (now.checked === target) return { ok: true, note: note(target ? 'note.alreadyOn' : 'note.alreadyOff', { name }) };
      want = (s) => s.checked === target;
    } else if (a.kind !== 'click') return { ok: false, note: note('note.noUncheck', { name }) };

    const look = async () => (await this.gate('look')).map(f => f.result.signature).join('\n');
    const before = await look(), url = (await this.tab()).url;
    await this.call('act', [at.i, a.kind, a.value], [at.frameId]);
    for (const end = Date.now() + this.verifyMs; ;) {
      if ((await this.tab()).url !== url) return { ok: true, moved: true, note: note('note.moved', { name }) };
      try {
        if (want) { const s = await state(); if (s && want(s)) return { ok: true, note: note('note.verified', { name }) }; }
        else if (await look() !== before) return { ok: true, note: note('note.changedPage', { name }) };
      } catch (e) { if (e instanceof Halt) throw e; }  // otherwise it is navigating; read again
      if (Date.now() > end) return { ok: false, note: note('note.noEffect', { name }) };
      await sleep(150);
    }
  }
}
