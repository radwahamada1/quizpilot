"""Local copies of how three popular quiz platforms build their pages, for testing Quizpilot against their markup.

These reproduce the patterns that trip up automation, not the platforms' look or code:
- /gforms: Google Forms style. Answer circles are bare <div role=radio> with the text in a separate span, a custom
  dropdown that opens a pop-up list, sections with Next, required-question checks, and a "Clear form" button.
- /msforms: Microsoft Forms style. One long page that needs scrolling, real inputs hidden behind styled labels,
  star ratings with only aria-labels, and a custom "Select your answer" dropdown.
- /moodle: Moodle quiz style. A ticking "Time left" clock, "a." / "b." answer numbering, Flag question and
  Clear my choice, a summary page, and a confirmation dialog before "Submit all and finish".
"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

CORRECT = {
    "gforms": {"planet": "Mars", "mammals": "Bat,Dolphin", "boil": "100 °C", "continents": "7"},
    "msforms": {"ocean": "Pacific", "confidence": "4", "author": "shakespeare", "prime": "2,7", "colour": "Green"},
    "moodle": {"q1": "Mars", "q2": "True", "q3": "7", "q4": "H2O"},
}

GFORMS = r"""<!doctype html><meta charset=utf-8><title>Science practice - Google Forms</title>
<style>body{font:14px Roboto,Arial,sans-serif;background:#f0ebf8;margin:0}main{max-width:640px;margin:12px auto}
.card{background:#fff;border-radius:8px;border:1px solid #dadce0;padding:24px;margin-bottom:12px}
.hdr{border-top:10px solid #673ab7}.title{font-size:32px}.req{color:#d93025}
.opt{display:flex;align-items:center;gap:12px;padding:8px 0;cursor:pointer}
.dot{width:20px;height:20px;border:2px solid #5f6368;border-radius:50%;box-sizing:border-box;cursor:pointer}
.box{width:18px;height:18px;border:2px solid #5f6368;border-radius:2px;box-sizing:border-box;cursor:pointer}
[aria-checked=true] .dot,[aria-checked=true].dot{border:6px solid #673ab7}[aria-checked=true].box{background:#673ab7;border-color:#673ab7}
[role=listbox]{display:inline-block;border:1px solid #dadce0;border-radius:4px;padding:10px 14px;cursor:pointer;min-width:140px}
.pop{position:absolute;background:#fff;box-shadow:0 2px 8px rgba(0,0,0,.3);border-radius:4px;padding:6px 0;z-index:5}
.pop [role=option]{padding:10px 18px;cursor:pointer}.pop[hidden]{display:none}
input.ans{border:0;border-bottom:1px solid #dadce0;font:inherit;padding:6px 0;width:50%;outline:0}
.err{color:#d93025;font-size:12px;margin-top:8px}.bar{display:flex;gap:10px;align-items:center}
[role=button]{display:inline-block;padding:9px 24px;border-radius:4px;background:#673ab7;color:#fff;cursor:pointer}
[role=button].flat{background:none;color:#673ab7}</style>
<main id=app></main>
<script>
const S = [
  [{k:'planet', t:'Which planet is known as the Red Planet?', w:'radio', o:['Venus','Mars','Jupiter']},
   {k:'mammals', t:'Which of these animals are mammals?', w:'check', o:['Dolphin','Shark','Bat','Trout']},
   {k:'boil', t:'What is the boiling point of water at sea level?', w:'drop', o:['90 °C','100 °C','120 °C']}],
  [{k:'continents', t:'How many continents are there?', w:'text'}],
];
const A = {}; let sec = 0;
const h = (s) => { const d = document.createElement('div'); d.innerHTML = s; return d.firstElementChild; };
function render() {
  const app = document.getElementById('app'); app.innerHTML = '';
  app.append(h(`<div class="card hdr"><div class=title>Science practice</div><p>Ungraded practice for this week's topics.</p><div class=req>* Indicates required question</div></div>`));
  for (const q of S[sec]) {
    const c = h(`<div class=card role=listitem><div role=heading aria-level=3 id=t-${q.k}>${q.t} <span class=req>*</span></div></div>`);
    if (q.w === 'radio' || q.w === 'check') {
      const g = h(`<div role=${q.w === 'radio' ? 'radiogroup' : 'list'} aria-labelledby=t-${q.k}></div>`);
      for (const o of q.o) {
        const row = h(`<label class=opt><div class=${q.w === 'radio' ? 'dot' : 'box'} role=${q.w === 'radio' ? 'radio' : 'checkbox'} aria-checked=false tabindex=0 data-value="${o}"></div><span dir=auto>${o}</span></label>`);
        const ctl = row.firstElementChild;
        row.onclick = (e) => { e.preventDefault();
          if (q.w === 'radio') { for (const x of g.querySelectorAll('[role=radio]')) x.setAttribute('aria-checked', x === ctl); A[q.k] = o; }
          else { ctl.setAttribute('aria-checked', ctl.getAttribute('aria-checked') !== 'true');
            A[q.k] = [...g.querySelectorAll('[aria-checked=true]')].map(x => x.dataset.value).sort().join(','); } };
        g.append(row);
      }
      c.append(g);
    }
    if (q.w === 'drop') {
      const box = h(`<div role=listbox aria-labelledby=t-${q.k} tabindex=0 aria-expanded=false><div role=option aria-selected=true>${A[q.k] || 'Choose'}</div></div>`);
      const pop = h(`<div class=pop role=presentation hidden></div>`);
      for (const o of ['Choose', ...q.o]) {
        const it = h(`<div role=option aria-selected=${A[q.k] === o} data-value="${o}">${o}</div>`);
        it.onclick = (e) => { e.stopPropagation(); if (o !== 'Choose') A[q.k] = o; pop.hidden = true;
          box.firstElementChild.textContent = A[q.k] || 'Choose'; box.setAttribute('aria-expanded', false);
          for (const x of pop.children) x.setAttribute('aria-selected', x === it); };
        pop.append(it);
      }
      box.onclick = () => { pop.hidden = !pop.hidden; box.setAttribute('aria-expanded', !pop.hidden); };
      c.append(box, pop);
    }
    if (q.w === 'text') {
      const i = h(`<input class=ans type=text aria-labelledby=t-${q.k} placeholder="Your answer" autocomplete=off>`);
      i.value = A[q.k] || ''; i.oninput = () => A[q.k] = i.value.trim(); c.append(i);
    }
    c.append(h('<div class=err></div>'));
    app.append(c);
  }
  const bar = h('<div class=bar></div>');
  const btn = (label, fn, cls = '') => { const b = h(`<div role=button tabindex=0 class="${cls}"><span>${label}</span></div>`); b.onclick = fn; bar.append(b); };
  const ok = () => { let good = true; S[sec].forEach((q, n) => { const e = app.querySelectorAll('.err')[n];
    e.textContent = A[q.k] ? '' : 'This is a required question'; good = good && !!A[q.k]; }); return good; };
  if (sec > 0) btn('Back', () => { sec--; render(); }, 'flat');
  if (sec < S.length - 1) btn('Next', () => { if (ok()) { sec++; render(); scrollTo(0, 0); } });
  else btn('Submit', async () => { if (!ok()) return;
    await fetch('/gforms/submit', {method: 'POST', body: JSON.stringify(A)});
    app.innerHTML = '<div class="card hdr"><div class=title>Science practice</div><p>Your response has been recorded.</p><a href="/gforms">Submit another response</a></div>'; });
  btn('Clear form', () => { for (const k in A) delete A[k]; sec = 0; render(); }, 'flat');
  app.append(bar);
}
render();
</script>"""

MSFORMS = r"""<!doctype html><meta charset=utf-8><title>Weekly practice quiz</title>
<style>body{font:15px 'Segoe UI',sans-serif;background:#eef3f8;margin:0}main{max-width:760px;margin:0 auto;background:#fff;padding:30px 40px}
.office-form-title{font-size:26px;margin-bottom:24px;color:#03787c}.q{margin:34px 0;min-height:160px}.qt{font-weight:600;margin-bottom:12px}
.office-form-question-choice{margin:6px 0}.office-form-question-choice label{display:flex;gap:10px;align-items:center;padding:8px;border-radius:4px;cursor:pointer}
.office-form-question-choice input{position:absolute;opacity:0;width:1px;height:1px}
.mark{width:18px;height:18px;border:1px solid #666;border-radius:50%;display:inline-block}
.office-form-question-choice input[type=checkbox]+.mark{border-radius:3px}
input:checked+.mark{background:#03787c;box-shadow:inset 0 0 0 3px #fff}
.stars span{font-size:26px;cursor:pointer;color:#bbb;padding:2px}.stars [aria-checked=true]{color:#03787c}
input.txt{width:100%;border:1px solid #ccc;padding:9px;font:inherit;box-sizing:border-box}
.dd button{font:inherit;padding:8px 12px;border:1px solid #ccc;background:#fff;min-width:200px;text-align:left}
.dd ul{list-style:none;padding:4px 0;margin:2px 0;border:1px solid #ccc;width:220px;background:#fff}.dd li{padding:7px 12px;cursor:pointer}
.dd ul[hidden]{display:none}button.submit{background:#03787c;color:#fff;border:0;padding:10px 30px;font:600 15px 'Segoe UI'}</style>
<main id=app><div class=office-form-title>Weekly practice quiz</div><form id=f></form></main>
<script>
const f = document.getElementById('f'), A = {};
const h = (s) => { const d = document.createElement('div'); d.innerHTML = s; return d.firstElementChild; };
const Q = (n, k, t) => { const q = h(`<div class=q><div class=qt id=qt${n}>${n}. ${t}</div></div>`); f.append(q); return q; };
const choice = (q, k, type, opts) => { for (const o of opts) {
  const c = h(`<div class=office-form-question-choice><label><input type=${type} name=${k} value="${o}"><span class=mark></span><span class=office-form-question-choice-text-span>${o}</span></label></div>`);
  c.querySelector('input').onchange = () => { A[k] = [...f.querySelectorAll(`[name=${k}]:checked`)].map(i => i.value).sort().join(','); };
  q.append(c); } };
choice(Q(1, 'ocean', 'Which is the largest ocean on Earth?'), 'ocean', 'radio', ['Atlantic', 'Indian', 'Pacific', 'Arctic']);
const r = Q(2, 'confidence', 'How confident do you feel about this week\'s topic? (4 stars means fairly confident)');
const stars = h('<div class=stars role=radiogroup aria-labelledby=qt2></div>');
for (let i = 1; i <= 5; i++) { const s = h(`<span role=radio aria-checked=false aria-label="${i} Star" tabindex=0>★</span>`);
  s.onclick = () => { A.confidence = String(i); for (const x of stars.children) x.setAttribute('aria-checked', x === s); }; stars.append(s); }
r.append(stars);
const t = Q(3, 'author', 'Who wrote "Romeo and Juliet"? Type the surname.');
const ti = h('<input class=txt aria-labelledby=qt3 placeholder="Enter your answer">'); ti.oninput = () => A.author = ti.value.trim().toLowerCase(); t.append(ti);
choice(Q(4, 'prime', 'Select all the prime numbers.'), 'prime', 'checkbox', ['2', '4', '7', '9']);
const d = Q(5, 'colour', 'What colour do you get by mixing blue and yellow?');
const dd = h('<div class=dd><button type=button aria-haspopup=listbox aria-labelledby=qt5>Select your answer</button><ul role=listbox hidden></ul></div>');
const [open, list] = dd.children;
for (const o of ['Purple', 'Green', 'Orange']) { const li = h(`<li role=option aria-selected=false>${o}</li>`);
  li.onclick = () => { A.colour = o; open.textContent = o; list.hidden = true; }; list.append(li); }
open.onclick = () => list.hidden = !list.hidden; d.append(dd);
const sub = h('<button type=button class=submit>Submit</button>');
sub.onclick = async () => { await fetch('/msforms/submit', {method: 'POST', body: JSON.stringify(A)});
  document.getElementById('app').innerHTML = '<div class=office-form-title>Weekly practice quiz</div><p>Your response was submitted.</p>'; };
f.append(sub);
</script>"""

MOODLE_HEAD = """<!doctype html><meta charset=utf-8><title>{title}</title>
<style>body{{font:15px 'Segoe UI',Roboto,sans-serif;margin:0;background:#f5f5f5}}.navbar{{background:#fff;padding:12px 24px;border-bottom:1px solid #ddd}}
.wrap{{display:flex;gap:20px;max-width:1100px;margin:20px auto}}main{{flex:1}}aside{{width:220px;background:#fff;padding:14px;border:1px solid #ddd;height:max-content}}
.que{{display:flex;gap:12px;margin-bottom:20px}}.info{{width:110px;background:#f8f9fa;border:1px solid #ddd;padding:8px;font-size:12px}}
.content{{flex:1;background:#e7f3f5;border:1px solid #cce;padding:14px}}.qtext{{margin-bottom:10px}}.answer div{{display:flex;gap:6px;align-items:center;margin:4px 0}}
.answernumber{{margin-right:4px}}#quiz-timer{{background:#fff;border:1px solid #c00;padding:4px 10px;display:inline-block;margin-bottom:10px}}
input[type=submit],button{{font:inherit;padding:7px 16px;margin:4px 4px 0 0;border:1px solid #0f6cbf;background:#0f6cbf;color:#fff;border-radius:4px}}
.btn-secondary{{background:#ced4da!important;color:#000!important;border-color:#ced4da!important}}
table{{border-collapse:collapse;background:#fff}}td,th{{border:1px solid #ddd;padding:6px 12px}}
.modal-backdrop{{position:fixed;inset:0;background:rgba(0,0,0,.5)}}.modal{{position:fixed;top:20%;left:30%;width:40%;background:#fff;padding:20px;border-radius:6px}}</style>
<div class=navbar>Learning portal</div><div class=wrap><main>
<h2>Practice quiz (ungraded)</h2>"""

MOODLE_NAV = """</main><aside><h3>Quiz navigation</h3>{links}<p><a href=/moodle/summary>Finish attempt ...</a></p></aside></div>
<script>let s = 899; setInterval(() => {{ const e = document.getElementById('quiz-timer'); if (!e) return; s--;
e.textContent = 'Time left ' + Math.floor(s / 3600) + ':' + String(Math.floor(s / 60) % 60).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0'); }}, 1000)</script>"""


def _que(n, qtext, body, state):
    return (f"<div class=que id=question-{n}><div class=info><h3>Question {n}</h3><div>{state}</div><div>Marked out of 1.00</div>"
            f"<button type=button class=btn-secondary>Flag question</button></div><div class=content>"
            f"<div class=qtext>{qtext}</div>{body}</div></div>")


def _mc(n, name, opts, got, letters=True):
    rows = ""
    for i, o in enumerate(opts):
        chk = " checked" if got == o else ""
        num = f"<span class=answernumber>{'abcd'[i]}. </span>" if letters else ""
        rows += (f"<div><input type=radio name={name} value='{o}' id=q{n}_{i} aria-labelledby=q{n}_{i}_label{chk}>"
                 f"<div data-region=answer-label id=q{n}_{i}_label>{num}<div class=flex-fill>{o}</div></div></div>")
    return f"<div class=answer>{rows}</div><a href='#'>Clear my choice</a>"


def moodle_page(page: int, got: dict) -> str:
    links = "".join(f"<a href=/moodle/attempt?page={(i - 1) // 2}>{i}</a> " for i in range(1, 5))
    state = lambda k: "Answer saved" if got.get(k) else "Not yet answered"
    if page == 0:
        body = (_que(1, "Which planet is known as the Red Planet?", _mc(1, "q1", ["Venus", "Mars", "Jupiter"], got.get("q1")), state("q1"))
                + _que(2, "Water boils at 100 °C at sea level.", _mc(2, "q2", ["True", "False"], got.get("q2"), letters=False), state("q2"))
                + "<input type=submit name=next value='Next page'>")
    else:
        body = (_que(3, "How many continents are there?",
                     f"<label for=q3a>Answer:</label> <input type=text name=q3 id=q3a size=10 value='{got.get('q3', '')}'>", state("q3"))
                + _que(4, "Choose the chemical formula of water.",
                       "<select name=q4><option value=''>Choose...</option>" + "".join(
                           f"<option{' selected' if got.get('q4') == o else ''}>{o}</option>" for o in ("CO2", "H2O", "NaCl"))
                       + "</select>", state("q4"))
                + "<input type=submit name=previous value='Previous page' class=btn-secondary> <input type=submit name=next value='Finish attempt ...'>")
    return (MOODLE_HEAD.format(title="Practice quiz: attempt")
            + f"<div id=quiz-timer>Time left 0:15:00</div><form method=post action=/moodle/attempt?page={page}>{body}</form>"
            + MOODLE_NAV.format(links=links))


def moodle_summary(got: dict) -> str:
    rows = "".join(f"<tr><td>{i}</td><td>{'Answer saved' if got.get(f'q{i}') else 'Not yet answered'}</td></tr>" for i in range(1, 5))
    return (MOODLE_HEAD.format(title="Practice quiz: attempt summary")
            + f"<h3>Summary of attempt</h3><table><tr><th>Question</th><th>Status</th></tr>{rows}</table>"
            + "<p><a href=/moodle/attempt?page=0><button type=button class=btn-secondary>Return to attempt</button></a></p>"
            + "<p>This attempt must be submitted by tomorrow.</p><button type=button id=finish>Submit all and finish</button>"
            + "<div id=dlg hidden><div class=modal-backdrop></div><div class=modal role=dialog aria-labelledby=dlgt>"
              "<h4 id=dlgt>Submit all your answers and finish?</h4><p>You will no longer be able to change your answers for this attempt.</p>"
              "<button type=button class=btn-secondary id=cancel>Cancel</button>"
              "<form method=post action=/moodle/finish style=display:inline><button type=submit>Submit all and finish</button></form></div></div>"
              "<script>finish.onclick = () => dlg.hidden = false; cancel.onclick = () => dlg.hidden = true;</script>"
            + MOODLE_NAV.format(links=""))


# A whole quiz on one long page, like many course sites: every question stacked, one Submit at the bottom.
LONG_Q = [
    ("What is the result of adding two vectors?", ["A scalar", "A vector", "A matrix", "A tensor"], "A vector"),
    ("Which operation gives the projection length of one vector onto another?", ["Cross product", "Dot product", "Vector addition", "Scalar multiplication"], "Dot product"),
    ("What is the determinant of a matrix used for?", ["Finding eigenvalues only", "Checking if it is invertible", "Transposing it", "Adding rows"], "Checking if it is invertible"),
    ("What is the probability of heads on a fair coin?", ["0.25", "0.5", "0.75", "1"], "0.5"),
    ("What is the sum of all probabilities in a distribution?", ["0", "0.3", "1 exactly", "Any value"], "1 exactly"),
    ("Two events that cannot happen together are called?", ["Independent", "Mutually exclusive", "Dependent", "Random"], "Mutually exclusive"),
    ("What is the identity matrix multiplied by a matrix A?", ["Zero", "A itself", "A transposed", "The inverse"], "A itself"),
    ("What is the expected value of a fair six-sided die?", ["3", "3.5", "4", "6"], "3.5"),
    ("What is the rank of a 3x3 matrix with all zero entries?", ["Rank 0", "Rank 1", "Rank 2", "Rank 3"], "Rank 0"),
    ("Which distribution describes counts of rare events?", ["Normal", "Uniform", "Poisson", "Beta"], "Poisson"),
]
CORRECT["long"] = {f"q{i}": a for i, (_, _, a) in enumerate(LONG_Q, 1)}
LONG = ("""<!doctype html><meta charset=utf-8><title>Quiz 1: Linear Algebra and Probability</title>
<style>body{font:16px system-ui,sans-serif;margin:0;background:#fff}nav{background:#222;color:#fff;padding:14px 24px}
main{max-width:900px;margin:20px auto;padding:0 20px}.q{margin:22px 0}.q h5{background:#eef;border-left:4px solid #36c;padding:10px 14px;margin:0 0 8px}
.o{display:flex;gap:10px;align-items:center;padding:9px 4px}button{font:inherit;padding:10px 26px;background:#2a8;color:#fff;border:0;border-radius:4px}</style>
<nav>Practice site · Quizzes</nav><main><h1>Quiz 1: Linear Algebra and Probability</h1>
<p>Test your knowledge. Practice only, not graded.</p><form id=f>"""
    + "".join(f"<div class=q><h5>{i}. {q}</h5>" + "".join(
        f"<label class=o><input type=radio name=q{i} value='{o}'> {o}</label>" for o in opts) + "</div>"
        for i, (q, opts, _) in enumerate(LONG_Q, 1))
    + """<button type=button id=sub>Submit Quiz</button></form><div id=res></div></main>
<script>sub.onclick = async () => { const A = {}; for (const r of f.querySelectorAll('input:checked')) A[r.name] = r.value;
  const s = await (await fetch('/long/submit', {method: 'POST', body: JSON.stringify(A)})).json();
  f.hidden = true; res.innerHTML = `<h2>Results</h2><p>You scored ${s.score} out of ${s.of}.</p>`; scrollTo(0, 0); };</script>""")


def serve(port: int = 0) -> ThreadingHTTPServer:
    got: dict[str, dict] = {"gforms": {}, "msforms": {}, "moodle": {}, "long": {}}
    done: set[str] = set()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def send(self, body: str, code: int = 200, location: str | None = None):
            data = body.encode()
            self.send_response(code)
            if location:
                self.send_header("Location", location)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            u = urlsplit(self.path)
            if u.path == "/long":
                self.send(LONG)
            elif u.path == "/gforms":
                self.send(GFORMS)
            elif u.path == "/msforms":
                self.send(MSFORMS)
            elif u.path == "/moodle/attempt":
                self.send(moodle_page(int(parse_qs(u.query).get("page", ["0"])[0]), got["moodle"]))
            elif u.path == "/moodle/summary":
                self.send(moodle_summary(got["moodle"]))
            elif u.path == "/moodle/review":
                score = sum(got["moodle"].get(k, "").strip().lower() == v.lower() for k, v in CORRECT["moodle"].items())
                self.send(MOODLE_HEAD.format(title="Practice quiz: review") + "<h3>Attempt review</h3><table>"
                          f"<tr><th>State</th><td>Finished</td></tr><tr><th>Grade</th><td>{score}.00 out of 4.00</td></tr></table>"
                          "<p><a href=/moodle/attempt?page=0>Finish review</a></p></main></div>")
            else:
                self.send("not found", 404)

        def do_POST(self):
            u = urlsplit(self.path)
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
            if u.path in ("/gforms/submit", "/msforms/submit"):
                site = u.path.split("/")[1]
                got[site].update(json.loads(raw))
                done.add(site)
                self.send("{}")
            elif u.path == "/long/submit":
                got["long"].update(json.loads(raw))
                done.add("long")
                self.send(json.dumps({"score": sum(score(server, "long").values()), "of": len(LONG_Q)}))
            elif u.path == "/moodle/attempt":
                form = parse_qs(raw, keep_blank_values=True)
                for k in ("q1", "q2", "q3", "q4"):
                    if form.get(k, [""])[0]:
                        got["moodle"][k] = form[k][0]
                page = int(parse_qs(u.query).get("page", ["0"])[0])
                nxt = form.get("next", [""])[0]
                if form.get("previous"):
                    self.send("", 303, f"/moodle/attempt?page={page - 1}")
                else:
                    self.send("", 303, "/moodle/summary" if nxt.startswith("Finish") else f"/moodle/attempt?page={page + 1}")
            elif u.path == "/moodle/finish":
                done.add("moodle")
                self.send("", 303, "/moodle/review")

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.got, server.done = got, done
    return server


def score(server, site: str) -> dict:
    got = server.got[site]
    return {k: got.get(k, "").strip().lower() == v.lower() for k, v in CORRECT[site].items()}
