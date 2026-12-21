"""Reads the whole screen: text, screenshot, and every usable control."""
from __future__ import annotations

import hashlib
import io
import re
import time
from dataclasses import dataclass, field

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import ElementHandle, Error as PWError, Page

from .permissions import Policy, Site

MAX_FULL_PAGE = 4000  # px; taller pages are read one viewport at a time

DESCRIBE = r"""
(el) => {
  const tag = el.tagName.toLowerCase();
  const c = (tag === 'label' && el.control) || el;
  const t = c.tagName === 'INPUT' ? c.type : '';
  const aria = c.getAttribute('role') || '';
  const txt = (e) => (e && (e.innerText || e.textContent) || '').trim().replace(/\s+/g, ' ');
  let role = 'button';
  if (t === 'radio' || aria === 'radio') role = 'radio';
  else if (t === 'checkbox' || aria === 'checkbox' || aria === 'switch') role = 'checkbox';
  else if (aria === 'option') role = 'option';
  else if (c.tagName === 'SELECT') role = 'select';
  else if (c.tagName === 'TEXTAREA' || c.isContentEditable ||
           (c.tagName === 'INPUT' && !['button', 'submit', 'reset', 'image'].includes(t))) role = 'text';
  else if (tag === 'a') role = 'link';
  let label = c.getAttribute('aria-label') || '';
  const by = c.getAttribute('aria-labelledby');
  if (!label && by) label = by.split(/\s+/).map(i => txt(document.getElementById(i))).join(' ').trim();
  if (!label && c.labels && c.labels.length) label = Array.from(c.labels).map(txt).join(' ');
  if (!label && c.tagName === 'INPUT' && role === 'button') label = c.value;
  if (!label && role !== 'select' && role !== 'text') label = txt(el);
  if (!label) { const i = el.querySelector('img[alt]'); if (i) label = i.alt; }
  if (!label) label = c.placeholder || c.title || c.alt || '';
  const at = (n) => c.getAttribute(n);
  let checked = null;
  if (t === 'radio' || t === 'checkbox') checked = c.checked;
  else for (const n of ['aria-checked', 'aria-selected', 'aria-pressed'])
    if (checked === null && at(n) !== null) checked = at(n) === 'true';
  let value = '';
  if (role === 'text' && t !== 'password') value = c.isContentEditable ? txt(c) : c.value;
  if (role === 'select' && c.selectedOptions[0]) value = txt(c.selectedOptions[0]);
  return {
    role, type: t, label: label.slice(0, 300), checked, value,
    options: role === 'select' ? Array.from(c.options).filter(o => !o.disabled).map(txt) : [],
    href: tag === 'a' ? String(el.href) : '',
    cls: el.getAttribute('class') || '',
  };
}
"""

COLLECT = r"""
() => {
  const SEL = 'button,a[href],input:not([type=hidden]),select,textarea,summary,[contenteditable=""],[contenteditable=true],' +
    ['button','radio','checkbox','option','link','tab','switch','menuitem'].map(r => `[role=${r}]`).join(',') +
    ',[onclick],[tabindex]:not([tabindex="-1"])';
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
  // Styled controls: the real input is hidden and its label is what people click.
  for (const e of all)
    if (e.tagName === 'LABEL' && visible(e) && e.control && !picked.has(e.control) && !off(e.control)) picked.add(e);
  // Plain elements made clickable by script.
  for (const e of all) {
    if (picked.has(e) || e.tagName === 'LABEL' || !visible(e) || getComputedStyle(e).cursor !== 'pointer') continue;
    const p = e.parentElement;
    if (p && getComputedStyle(p).cursor === 'pointer') continue;
    if (e.closest('label') || off(e) || [...picked].some(x => x.contains(e) || e.contains(x))) continue;
    picked.add(e);
  }
  return all.filter(e => picked.has(e));
}
"""


@dataclass
class Element:
    id: int
    handle: ElementHandle
    role: str
    label: str
    type: str = ""
    checked: bool | None = None
    value: str = ""
    options: list[str] = field(default_factory=list)
    href: str = ""
    cls: str = ""
    box: dict | None = None

    def describe(self) -> str:
        bits = [f"[{self.id}] {self.role}",
                repr(self.label) if self.label else "(no text; see its number in the screenshot)"]
        if self.checked is not None:
            bits.append("selected" if self.checked else "not selected")
        if self.value:
            bits.append(f"value={self.value!r}")
        if self.options:
            bits.append(f"options={self.options}")
        return " ".join(bits)


@dataclass
class Observation:
    url: str
    title: str
    text: str
    site: Site
    elements: list[Element]
    screenshot: bytes
    signature: str
    can_scroll: bool

    def element(self, i: int | None) -> Element | None:
        return next((e for e in self.elements if e.id == i), None)


def check_page(page: Page, policy: Policy) -> tuple[Site, str, str]:
    """Run the gate on the live page. Called before every read and every action."""
    policy.require_url(page.url)
    texts, heads = [], []
    for f in page.frames:
        try:
            t, h = f.evaluate("""() => [document.body ? document.body.innerText : '',
                [...document.querySelectorAll('h1,h2,h3,legend')].map(e => e.innerText).join('\\n')]""")
        except PWError:
            if f == page.main_frame:
                raise  # never act on a page whose text couldn't be checked
            continue
        texts.append(t)
        heads.append(h)
    title, text = page.title(), "\n".join(texts)
    return policy.require_page(page.url, title, "\n".join(heads), text), title, text


def describe(handle: ElementHandle) -> dict:
    return handle.evaluate(DESCRIBE)


def collect(page: Page, policy: Policy) -> list[Element]:
    out: list[Element] = []
    for frame in page.frames:
        embedded = frame != page.main_frame
        if embedded and not frame.url.startswith("about:") and not policy.site_for(frame.url):
            continue  # controls in third-party frames are off limits
        try:
            for prop in frame.evaluate_handle(COLLECT).get_properties().values():
                h = prop.as_element()
                if h is None:
                    continue
                d = describe(h)
                if d["type"] in ("password", "file"):
                    continue
                out.append(Element(id=len(out) + 1, handle=h, box=h.bounding_box(), **d))
        except PWError:
            if not embedded:
                raise
    return out


def signature(page: Page, elements: list[Element], text: str) -> str:
    """Fingerprint of task state. Clocks are dropped so a ticking timer isn't 'progress'."""
    text = re.sub(r"\d+:\d\d(:\d\d)?|\d+\s*(s|sec|secs|seconds?|min|minutes?)\b", "", text)
    state = [(e.role, e.label, e.checked, e.value, e.cls) for e in elements]
    return hashlib.sha256(repr((page.url, " ".join(text.split()), state)).encode()).hexdigest()


def snapshot(page: Page, policy: Policy) -> tuple[Site, str, str, list[Element], str]:
    site, title, text = check_page(page, policy)
    els = collect(page, policy)
    return site, title, text, els, signature(page, els, text)


def settle(page: Page, policy: Policy, timeout: float = 5.0):
    """Wait until two consecutive reads agree, instead of sleeping a fixed time."""
    try:
        page.wait_for_load_state("domcontentloaded", timeout=15000)
    except PWError:
        pass
    end, last = time.monotonic() + timeout, None
    while True:
        snap = None
        try:
            snap = snapshot(page, policy)
        except PWError:  # navigated mid-read
            if time.monotonic() > end:
                raise
        if snap and (snap[4] == last or time.monotonic() > end):
            return snap
        last = snap[4] if snap else None
        page.wait_for_timeout(120)


def observe(page: Page, policy: Policy) -> Observation:
    site, title, text, els, sig = settle(page, policy)
    height, sx, sy, view_h = page.evaluate(
        "() => [document.documentElement?.scrollHeight ?? 0, scrollX, scrollY, innerHeight]")
    full = height <= MAX_FULL_PAGE
    png = page.screenshot(full_page=full)
    policy.require_url(page.url)  # it may have navigated during capture
    return Observation(page.url, title, text, site, els,
                       _number(png, els, sx if full else 0, sy if full else 0),
                       sig, can_scroll=not full and sy + view_h < height - 2)


def _number(png: bytes, els: list[Element], dx: float, dy: float) -> bytes:
    """Draw each control's number on the screenshot, so unlabelled images can be chosen."""
    img = Image.open(io.BytesIO(png)).convert("RGB")
    draw, font = ImageDraw.Draw(img), ImageFont.load_default(13)
    for e in els:
        if not e.box:
            continue
        x, y = e.box["x"] + dx, e.box["y"] + dy
        draw.rectangle([x, y, x + e.box["width"], y + e.box["height"]], outline=(220, 0, 90), width=1)
        tag = str(e.id)
        w = draw.textlength(tag, font=font) + 6
        tx, ty = max(0, x - w), max(0, y)
        draw.rectangle([tx, ty, tx + w, ty + 16], fill=(220, 0, 90))
        draw.text((tx + 3, ty), tag, fill="white", font=font)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()
