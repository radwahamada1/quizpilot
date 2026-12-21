"""A second fake quiz, built the way many learning sites are: one page that redraws itself, custom widgets,
a check-then-continue step, a question inside a web component and one inside a same-site frame."""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

ANSWERS = {"tf": "true", "planet": "Jupiter", "minutes": "120", "capital": "tokyo",
           "mammal": "Dolphin", "even": "4,8", "colour": "Green"}

APP = r"""<!doctype html><meta charset=utf-8><title>Sprint check-in</title>
<style>body{font:17px system-ui;margin:30px 60px;max-width:760px}
.btn{display:inline-block;padding:8px 18px;margin:6px;border:1px solid #567;border-radius:6px;cursor:pointer;user-select:none}
.btn[aria-pressed=true],.chip[aria-checked=true]{background:#246;color:#fff}
.chip{display:inline-block;padding:6px 14px;margin:4px;border:1px solid #888;border-radius:14px;cursor:pointer}
[role=listbox]{list-style:none;padding:0;border:1px solid #888;width:200px}[role=option]{padding:6px;cursor:pointer}
#fb{font-weight:bold;margin:10px 0}iframe{border:1px solid #ccc;width:420px;height:150px}</style>
<div id=app></div>
<script>
const Q = [
 {k:'tf', text:'True or false: the Pacific is the largest ocean on Earth.', w:'tf'},
 {k:'planet', text:'Which planet is the largest in our solar system?', w:'listbox', opts:['Mars','Jupiter','Venus']},
 {k:'minutes', text:'How many minutes are there in 2 hours?', w:'number'},
 {k:'capital', text:'Write the name of the capital city of Japan.', w:'textarea'},
 {k:'mammal', text:'Which of these animals is a mammal?', w:'shadow', opts:['Shark','Dolphin','Trout']},
 {k:'even', text:'Select every even number.', w:'chips', opts:['3','4','7','8']},
 {k:'colour', text:'What colour do you get by mixing blue and yellow paint?', w:'frame'},
];
let i = +(new URLSearchParams(location.search).get('q') || 0), value = '';
const app = document.getElementById('app');
const el = (h) => { const d = document.createElement('div'); d.innerHTML = h; return d.firstElementChild; };
const btn = (label, fn) => { const b = el(`<div class=btn role=button tabindex=0>${label}</div>`); b.onclick = fn; return b; };

class QuizChoice extends HTMLElement {
  connectedCallback() {
    const r = this.attachShadow({mode:'open'});
    r.innerHTML = JSON.parse(this.dataset.opts).map(o => `<label><input type=radio name=m value="${o}"> ${o}</label><br>`).join('');
    r.addEventListener('change', e => { value = e.target.value; });
  }
}
customElements.define('quiz-choice', QuizChoice);

function render() {
  app.innerHTML = ''; value = '';
  if (i >= Q.length) {
    app.append(el('<h1>All done</h1>'), el('<p>Press Finish to send your answers.</p>'),
      btn('Finish', async () => {
        const r = await (await fetch('/finish', {method:'POST'})).json();
        app.innerHTML = `<h1>Results</h1><p>You scored ${r.score} out of ${r.total}.</p>`;
      }));
    return;
  }
  const q = Q[i];
  app.append(el(`<h2>Question ${i + 1} of ${Q.length}</h2>`), el(`<p>${q.text}</p>`));
  const box = el('<div></div>'); app.append(box);
  if (q.w === 'tf') for (const v of ['True', 'False']) {
    const b = btn(v, () => { for (const o of box.children) o.setAttribute('aria-pressed', o === b); value = v.toLowerCase(); });
    b.setAttribute('aria-pressed', 'false'); box.append(b);
  }
  if (q.w === 'listbox') {
    const open = el('<button type=button aria-haspopup=listbox>Choose a planet</button>');
    const list = el('<ul role=listbox hidden></ul>');
    for (const o of q.opts) {
      const li = el(`<li role=option aria-selected=false>${o}</li>`);
      li.onclick = () => { value = o; open.textContent = o; list.hidden = true; };
      list.append(li);
    }
    open.onclick = () => { list.hidden = !list.hidden; };
    box.append(open, list);
  }
  if (q.w === 'number') { const n = el('<label>Minutes <input type=number min=0></label>'); n.oninput = e => value = e.target.value; box.append(n); }
  if (q.w === 'textarea') { const t = el('<label>Your answer<br><textarea rows=2></textarea></label>'); t.oninput = e => value = e.target.value; box.append(t); }
  if (q.w === 'shadow') { const c = el('<quiz-choice></quiz-choice>'); c.dataset.opts = JSON.stringify(q.opts); box.append(c); }
  if (q.w === 'chips') {
    const picked = new Set();
    for (const o of q.opts) {
      const c = el(`<span class=chip role=checkbox aria-checked=false tabindex=0>${o}</span>`);
      c.onclick = () => { picked.has(o) ? picked.delete(o) : picked.add(o); c.setAttribute('aria-checked', picked.has(o));
        value = [...picked].sort().join(','); };
      box.append(c);
    }
  }
  if (q.w === 'frame') {
    const f = el('<iframe src="/frame" title="Colour question"></iframe>');
    f.onload = () => f.contentDocument.addEventListener('change', e => { value = e.target.value; });
    box.append(f);
  }
  const fb = el('<div id=fb role=status></div>'); app.append(fb);
  const check = btn('Check answer', async () => {
    if (!value) { fb.textContent = 'Pick an answer first.'; return; }
    const r = await (await fetch('/answer', {method:'POST', body:new URLSearchParams({k:q.k, v:value})})).json();
    fb.textContent = r.correct ? 'Correct!' : 'Not quite.';
    check.remove();
    app.append(btn('Continue', () => { i++; render(); }));
  });
  app.append(check);
}
render();
</script>"""

FRAME = """<!doctype html><meta charset=utf-8><style>body{font:16px system-ui}</style>""" + "".join(
    f'<label><input type=radio name=c value="{o}"> {o}</label><br>' for o in ("Purple", "Green", "Orange"))


def serve(port: int = 0) -> ThreadingHTTPServer:
    got: dict[str, str] = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def send(self, body: str, kind: str = "text/html; charset=utf-8"):
            data = body.encode()
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/":
                got.clear()
            self.send(FRAME if path == "/frame" else APP)

        def do_POST(self):
            path = urlsplit(self.path).path
            if path == "/answer":
                form = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
                k, v = form["k"][0], form["v"][0].strip()
                got[k] = v
                self.send(json.dumps({"correct": v.lower() == ANSWERS[k].lower()}), "application/json")
            else:
                score = sum(got.get(k, "").lower() == v.lower() for k, v in ANSWERS.items())
                self.send(json.dumps({"score": score, "total": len(ANSWERS)}), "application/json")

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.answers = got
    return server
