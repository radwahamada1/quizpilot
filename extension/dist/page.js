// Injected into the quiz tab. Reads the page and works its controls; makes no decisions.
(() => {
  if (globalThis.__rtask) return;
  const SEL = 'button,a[href],input:not([type=hidden]),select,textarea,summary,[contenteditable=""],[contenteditable=true],' +
    ['button', 'radio', 'checkbox', 'option', 'link', 'tab', 'switch', 'menuitem'].map(r => `[role=${r}]`).join(',') +
    ',[onclick],[tabindex]:not([tabindex="-1"])';
  const MARK = 'rtask-marks';
  let els = [];
  const txt = (e) => ((e && (e.innerText || e.textContent)) || '').trim().replace(/\s+/g, ' ');

  // Text of the nearest surrounding row that holds no other control, e.g. <label><div role=radio></div><span>Mars</span>.
  function rowText(el) {
    for (let p = el.parentElement, n = 0; p && p !== document.body && n < 4; p = p.parentElement, n++) {
      if ([...p.querySelectorAll(SEL)].some(o => o !== el && !el.contains(o))) return '';
      const s = txt(p);
      if (s) return s.length <= 200 ? s : '';
    }
    return el.getAttribute('data-value') || el.getAttribute('data-answer-value') || '';
  }

  function describe(el) {
    const tag = el.tagName.toLowerCase();
    const c = (tag === 'label' && el.control) || el;
    const t = c.tagName === 'INPUT' ? c.type : '';
    const at = (n) => c.getAttribute(n);
    const aria = at('role') || '';
    let role = 'button';
    if (t === 'radio' || aria === 'radio') role = 'radio';
    else if (t === 'checkbox' || aria === 'checkbox' || aria === 'switch') role = 'checkbox';
    else if (aria === 'option') role = 'option';
    else if (c.tagName === 'SELECT') role = 'select';
    else if (c.tagName === 'TEXTAREA' || c.isContentEditable ||
      (c.tagName === 'INPUT' && !['button', 'submit', 'reset', 'image'].includes(t))) role = 'text';
    else if (tag === 'a') role = 'link';
    let label = at('aria-label') || '';
    if (!label && at('aria-labelledby')) label = at('aria-labelledby').split(/\s+/).map(i => txt(document.getElementById(i))).join(' ').trim();
    if (!label && c.labels && c.labels.length) label = Array.from(c.labels).map(txt).join(' ');
    if (!label && c.tagName === 'INPUT' && role === 'button') label = c.value;
    if (!label && role !== 'select' && role !== 'text') label = txt(el);
    if (!label) label = el.querySelector('img[alt]')?.alt || '';
    // Choices drawn as a bare circle or box (Google Forms and others) keep their text beside them, not inside.
    if (!label && ['radio', 'checkbox', 'option'].includes(role)) label = rowText(el);
    if (!label) label = c.placeholder || c.title || c.alt || '';
    let checked = null;
    if (t === 'radio' || t === 'checkbox') checked = c.checked;
    else for (const n of ['aria-checked', 'aria-selected', 'aria-pressed'])
      if (checked === null && at(n) !== null) checked = at(n) === 'true';
    let value = '';
    if (role === 'text' && t !== 'password') value = c.isContentEditable ? txt(c) : c.value;
    if (role === 'select' && c.selectedOptions[0]) value = txt(c.selectedOptions[0]);
    const r = el.getBoundingClientRect();
    return {
      role, type: t, label: label.slice(0, 300), checked, value,
      options: role === 'select' ? Array.from(c.options).filter(o => !o.disabled).map(txt) : [],
      href: tag === 'a' ? String(el.href) : '', cls: el.getAttribute('class') || '',
      inView: r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth,
    };
  }

  function collect() {
    const all = [];
    const walk = (root) => {
      for (const e of root.querySelectorAll('*')) { all.push(e); if (e.shadowRoot) walk(e.shadowRoot); }
    };
    walk(document);
    const visible = (e) => {
      const r = e.getBoundingClientRect(), s = getComputedStyle(e);
      return r.width > 3 && r.height > 3 && s.visibility !== 'hidden' && s.display !== 'none' &&
        +s.opacity > 0.05 && r.right + scrollX > 0 && r.bottom + scrollY > 0;
    };
    const off = (e) => e.matches(':disabled') || e.closest('[aria-disabled=true],[inert]');
    const picked = new Set();
    for (const e of all) if (e.matches(SEL) && visible(e) && !off(e)) picked.add(e);
    for (const e of all)
      if (e.tagName === 'LABEL' && visible(e) && e.control && !picked.has(e.control) && !off(e.control)) picked.add(e);
    for (const e of all) {
      if (picked.has(e) || e.tagName === 'LABEL' || !visible(e) || getComputedStyle(e).cursor !== 'pointer') continue;
      const p = e.parentElement;
      if (p && getComputedStyle(p).cursor === 'pointer') continue;
      if (e.closest('label') || off(e) || [...picked].some(x => x.contains(e) || e.contains(x))) continue;
      picked.add(e);
    }
    return all.filter(e => picked.has(e) && !['password', 'file'].includes(e.type));
  }

  // Fingerprint of task state. Clocks are dropped so a ticking timer isn't "progress".
  function signature(list) {
    const text = document.body.innerText.replace(/\d+:\d\d(:\d\d)?|\d+\s*(s|sec|secs|seconds?|min|minutes?)\b/g, '');
    return JSON.stringify([location.href, text.replace(/\s+/g, ' '),
      list.map(describe).map(d => [d.role, d.label, d.checked, d.value, d.cls])]);
  }

  function info(list) {
    const doc = document.documentElement;
    return {
      ready: document.readyState !== 'loading', url: location.href, title: document.title,
      text: document.body?.innerText || '',
      headings: [...document.querySelectorAll('h1,h2,h3,legend')].map(e => e.innerText).join('\n'),
      signature: document.body ? signature(list) : '',
      canScroll: scrollY + innerHeight < doc.scrollHeight - 2,
      canScrollUp: scrollY > 2,
      unanswered: unanswered(),
    };
  }

  // Questions with no answer yet: radio groups with nothing chosen, and required fields left empty.
  // Used to stop a final Submit while something further up or down the page is still blank.
  function unanswered() {
    const groups = new Map();
    for (const r of document.querySelectorAll('input[type=radio]')) {
      const key = r.name ? `${r.form?.id || 'f'}|${r.name}` : r;
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(r);
    }
    for (const g of document.querySelectorAll('[role=radiogroup]')) {
      const items = [...g.querySelectorAll('[role=radio]')];
      if (items.length) groups.set(g, items);
    }
    const shown = (e) => { const c = (e.labels && e.labels[0]) || e, b = c.getBoundingClientRect(), st = getComputedStyle(c);
      return (b.width > 0 || b.height > 0) && st.visibility !== 'hidden' && st.display !== 'none'; };
    const out = [];
    for (const items of groups.values()) {
      if (!items.some(shown) || items.some(e => e.disabled)) continue;
      if (items.some(e => e.checked || e.getAttribute('aria-checked') === 'true')) continue;
      out.push(questionText(items));
    }
    for (const e of document.querySelectorAll('input[required],textarea[required],select[required],[aria-required=true]'))
      if (shown(e) && ['INPUT', 'TEXTAREA', 'SELECT'].includes(e.tagName) && !['radio', 'checkbox'].includes(e.type) && !e.value.trim())
        out.push(questionText([e]));
    return out;
  }

  // The question a group of controls belongs to: its legend or label, or the nearest text above the first control.
  function questionText(items) {
    const first = items[0];
    const own = first.closest('fieldset')?.querySelector('legend') ||
      document.getElementById(first.closest('[role=radiogroup]')?.getAttribute('aria-labelledby') || '');
    if (own && txt(own)) return txt(own).slice(0, 160);
    const optionText = new Set(items.map(e => txt((e.labels && e.labels[0]) || e.parentElement)));
    for (let row = first; row && row !== document.body; row = row.parentElement) {
      for (let p = row.previousElementSibling; p; p = p.previousElementSibling) {
        const s = txt(p);
        if (s && !optionText.has(s) && !p.querySelector('input,[role=radio]')) return s.slice(0, 160);
        if (p.querySelector('input,[role=radio]')) break;
      }
    }
    return txt(first.parentElement).slice(0, 160) || '(a question)';
  }

  // Compare option text loosely: "100°C" matches "100 °C", case and spacing are ignored.
  const norm = (s) => String(s || '').toLowerCase().normalize('NFKC').replace(/[\s\u00a0'"`.,:;!?()\[\]-]+/g, '');

  // Custom dropdowns (Google Forms, Microsoft Forms and others) are a box that opens a pop-up list when clicked.
  async function pick(el, value) {
    const want = norm(value);
    const box = el.closest('[role=listbox],[role=combobox],[aria-haspopup]') || el;
    const shown = (o) => { const r = o.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(o).visibility !== 'hidden'; };
    const find = () => {
      const all = [...document.querySelectorAll('[role=option],[role=menuitem],[role=menuitemradio],li,[data-value]')]
        .filter(o => shown(o) && !(box.contains(o) && o.getAttribute('aria-selected') === 'true' && box.getAttribute('aria-expanded') !== 'true'));
      return all.find(o => norm(txt(o)) === want) || all.find(o => norm(o.getAttribute('data-value')) === want) ||
        all.find(o => want && norm(txt(o)).includes(want) && txt(o).length < 120);
    };
    let o = box.getAttribute('aria-expanded') === 'true' ? find() : null;
    if (!o) {
      box.scrollIntoView({ block: 'center', behavior: 'instant' });
      box.click();
      for (let n = 0; n < 15 && !(o = find()); n++) await new Promise(r => setTimeout(r, 100));
    }
    if (!o) return false;
    o.scrollIntoView({ block: 'nearest', behavior: 'instant' });
    o.click();
    await new Promise(r => setTimeout(r, 150));
    return norm(txt(box)).includes(want) || o.getAttribute('aria-selected') === 'true' || o.getAttribute('aria-checked') === 'true';
  }

  function setValue(c, v) {
    c.focus();
    if (c.isContentEditable) c.textContent = v;
    else {  // go through the native setter so React and Vue notice
      const proto = { INPUT: HTMLInputElement, TEXTAREA: HTMLTextAreaElement, SELECT: HTMLSelectElement }[c.tagName];
      Object.getOwnPropertyDescriptor(proto.prototype, 'value').set.call(c, v);
    }
    c.dispatchEvent(new Event('input', { bubbles: true }));
    c.dispatchEvent(new Event('change', { bubbles: true }));
  }

  globalThis.__rtask = {
    look: () => info(collect()),
    read() { els = collect(); return { ...info(els), controls: els.map(describe) }; },
    state: (i) => (els[i]?.isConnected ? describe(els[i]) : null),
    mark(first) {
      this.unmark();
      const box = document.createElement('div');
      box.id = MARK;
      box.style.cssText = 'position:fixed;inset:0;pointer-events:none;z-index:2147483647';
      els.forEach((e, i) => {
        const r = e.getBoundingClientRect();
        if (r.bottom <= 0 || r.top >= innerHeight) return;
        const o = document.createElement('div'), n = document.createElement('div');
        o.style.cssText = `position:absolute;left:${r.left}px;top:${r.top}px;width:${r.width}px;height:${r.height}px;outline:1px solid #dc005a`;
        n.style.cssText = 'position:absolute;right:100%;top:0;background:#dc005a;color:#fff;font:12px/15px sans-serif;padding:0 3px';
        if (r.left < 20) n.style.cssText += ';right:auto;left:0';
        n.textContent = first + i;
        o.append(n); box.append(o);
      });
      document.documentElement.append(box);
      return new Promise(ok => requestAnimationFrame(() => requestAnimationFrame(() => ok(true))));
    },
    unmark() { document.getElementById(MARK)?.remove(); },
    // 'down', 'up' or 'top' by most of a screen, or bring control i into view.
    scroll(dir = 'down', i = null) {
      if (i !== null) { const el = els[i]; if (!el?.isConnected) return false; el.scrollIntoView({ block: 'center', behavior: 'instant' }); return true; }
      const y = scrollY;
      if (dir === 'top') scrollTo({ top: 0, behavior: 'instant' });
      else scrollBy({ top: (dir === 'up' ? -1 : 1) * innerHeight * 0.8, behavior: 'instant' });
      return scrollY !== y;
    },
    unanswered: () => unanswered(),
    act(i, kind, value) {
      const el = els[i];
      if (!el?.isConnected) return false;
      const c = (el.tagName === 'LABEL' && el.control) || el;
      el.scrollIntoView({ block: 'center', behavior: 'instant' });
      if (kind === 'type') setValue(c, value);
      else if (kind === 'select' && c.tagName !== 'SELECT') return pick(el, value);
      else if (kind === 'select') setValue(c, [...c.options].find(o => norm(txt(o)) === norm(value)).value);
      else el.click();
      return true;
    },
  };
})();
