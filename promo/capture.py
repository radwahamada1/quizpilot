"""Records real Quizpilot footage for the promo: the setup screen and a full run on the practice quiz.

The extension, the quiz and every click are real. Only Google is a local stand-in, with written answers and a short
pause per step so the run is paced like a live one. Frames come from Chrome's screencast, two per CSS pixel.
"""
import base64
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import rtask.demo as demo  # noqa: E402
from rtask.demo import serve  # noqa: E402
from test_extension import scripted  # noqa: E402

OUT = Path(__file__).resolve().parent / "footage"

# The practice quiz dressed as a modern learning site for the camera. Same markup, so Quizpilot sees the same page.
demo.STYLE = """<style>
*{box-sizing:border-box}
body{margin:0;min-height:100vh;font:17px/1.5 'Segoe UI',system-ui,sans-serif;color:#1d2433;
  background:radial-gradient(1200px 600px at 80% -10%,#e9e7ff,transparent),linear-gradient(#f6f7fb,#eef0f7);padding:64px 0}
body>*{max-width:720px;margin-left:auto!important;margin-right:auto!important}
h1{font-size:13px;letter-spacing:.12em;text-transform:uppercase;color:#6b5cff;margin:0 0 14px;font-weight:700}
h1::after{content:'';display:block;height:6px;border-radius:3px;margin-top:12px;background:#e3e1f5}
form,body>p{background:#fff;border-radius:20px;padding:34px 38px;box-shadow:0 20px 50px -20px rgba(40,30,120,.25),0 2px 6px rgba(0,0,0,.04)}
form>p:first-child,form>p{font-size:24px;font-weight:650;margin:0 0 22px;color:#141a2b}
label{display:flex;align-items:center;gap:12px;margin:10px 0;padding:14px 16px;border:1.5px solid #e3e5ee;border-radius:12px;
  cursor:pointer;font-size:17px;background:#fafbfe}
label:has(input:checked){border-color:#6b5cff;background:#f1efff;box-shadow:0 0 0 4px rgba(107,92,255,.12)}
input[type=radio],input[type=checkbox]{width:19px;height:19px;accent-color:#6b5cff;margin:0}
label input:not([type=radio]):not([type=checkbox]),select{font:inherit;padding:8px 12px;border:1.5px solid #d9dbe6;border-radius:10px;margin-left:8px}
.pic{display:inline-block;border:1.5px solid #e3e5ee;border-radius:14px;padding:14px;margin:6px 10px 6px 0;cursor:pointer;background:#fafbfe}
.pic[aria-checked=true]{border-color:#6b5cff;background:#f1efff;box-shadow:0 0 0 4px rgba(107,92,255,.12)}
.card input{position:absolute;opacity:0}.card{display:inline-flex;margin-right:10px}
svg text{font:13px 'Segoe UI',sans-serif;fill:#5b6275}
.pic svg *{fill:#5b8cff}form>svg rect{fill:#ff8a5b}form>svg{display:block;margin:0 0 10px}
button{font:600 16px 'Segoe UI',system-ui;margin-top:24px;padding:12px 30px;border:0;border-radius:12px;color:#fff;
  background:linear-gradient(135deg,#6b5cff,#8f5cff);box-shadow:0 8px 20px -6px rgba(107,92,255,.6);cursor:pointer}
button:disabled{background:#cfd2de;box-shadow:none}
body>a{display:block;width:max-content;margin-top:22px!important;margin-left:calc(50% - 360px)!important}
a{display:inline-block;margin-top:6px;padding:12px 30px;border-radius:12px;color:#fff;text-decoration:none;font-weight:600;
  background:linear-gradient(135deg,#6b5cff,#8f5cff)}
</style>"""
QUIZ_W, PANEL_W, H = 1180, 400, 860

NICE = {  # what the stand-in "Gemini" says for each demo question
    "capital": ("What is the capital of Australia?", "Canberra", 0.98,
                "Sydney and Melbourne are the largest cities, but Canberra was built as the capital."),
    "three sides": ("Which picture shows a shape with exactly three sides?", "The triangle", 0.99,
                    "The second picture is the only shape with three straight sides."),
    "chart": ("Which day had the most visitors?", "Wed", 0.96, "The Wednesday bar is the tallest, at 11."),
    "prime": ("Select all prime numbers.", "2 and 7", 0.97, "4 and 9 have other factors; 2 and 7 don't."),
    "formula": ("Choose the chemical formula of water.", "H2O", 0.99, "Two hydrogen atoms and one oxygen atom."),
    "divided": ("What is 144 divided by 12?", "12", 0.99, "12 × 12 = 144."),
}


def answer(text, searched):
    time.sleep(1.1)  # thinking time, so the footage breathes
    if "You scored" in text:  # the styled page shows the "Results" heading in capitals, which scripted() doesn't expect
        return {**scripted("Results " + text, searched), "reasoning": re.search(r"You scored.*?\.", text).group(0)}
    d = scripted(text, searched)
    if d["status"] == "question" and d["question"] in NICE:
        q, a, c, why = NICE[d["question"]]
        d.update(question=q, answer=a, confidence=c, reasoning=why)
    if d["status"] == "complete":
        d["reasoning"] = re.search(r"You scored.*?\.", text).group(0)
    return d


class Api(ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), self.Handler)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def send(self, payload):
            data = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):  # the key check
            time.sleep(0.9)
            self.send({"models": [{"name": "models/gemini-3.5-flash-lite"}]})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            parts = [c.get("text", "") for c in body["input"]]
            if "tools" in body:
                time.sleep(1.4)
                content = [{"type": "text", "text": "Visitor counts by day.", "annotations": [
                    {"type": "url_citation", "url": "https://example.org/visitors", "title": "Weekly visitor report",
                     "start_index": 0, "end_index": 5}]}]
            else:
                content = [{"type": "text", "text": json.dumps(answer(parts[1], "<web_findings>" in parts[-1]))}]
            self.send({"id": "i", "status": "completed", "steps": [{"type": "model_output", "content": content}]})


def start(server):
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_address[1]}"


class Recorder:
    """Saves every frame Chrome paints for one page, with its time."""

    def __init__(self, ctx, page, name):
        self.dir = OUT / name
        shutil.rmtree(self.dir, ignore_errors=True)
        self.dir.mkdir(parents=True)
        self.frames, self.cdp = [], ctx.new_cdp_session(page)
        self.cdp.on("Page.screencastFrame", self.frame)
        w, h = page.viewport_size["width"], page.viewport_size["height"]
        self.cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 92, "maxWidth": w * 2, "maxHeight": h * 2})

    def frame(self, f):
        n = len(self.frames)
        (self.dir / f"{n:05d}.jpg").write_bytes(base64.b64decode(f["data"]))
        self.frames.append({"file": f"{n:05d}.jpg", "t": f["metadata"]["timestamp"]})
        self.cdp.send("Page.screencastFrameAck", {"sessionId": f["sessionId"]})

    def stop(self):
        self.cdp.send("Page.stopScreencast")
        return self.frames


def main():
    api, quiz = Api(), serve()
    api_url, quiz_url = start(api), start(quiz)
    ext = ROOT / "extension"
    subprocess.run(["node", "build.mjs", "--test", api_url], cwd=ext, check=True, capture_output=True)
    marks, tracks = {}, {}
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            tempfile.mkdtemp(dir=ROOT / ".tmp"), channel="chrome", headless=True, device_scale_factor=2,
            viewport={"width": QUIZ_W, "height": H}, ignore_default_args=["--disable-extensions"],
            args=["--enable-unsafe-extension-debugging"])
        ctx.browser.new_browser_cdp_session().send("Extensions.loadUnpacked", {"path": str(ext / "dist-test")})
        tab = ctx.new_page()
        tab.goto(quiz_url + "/")
        sw = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker")
        tab_id = sw.evaluate("async (u) => (await chrome.tabs.query({})).filter(t => t.url === u).at(-1).id", tab.url)
        with ctx.expect_page() as info:
            sw.evaluate("(id) => chrome.windows.create({url: `panel.html?tab=${id}`, type: 'popup'})", tab_id)
        panel = info.value
        panel.set_viewport_size({"width": PANEL_W, "height": H})
        panel.wait_for_load_state()
        panel.evaluate("() => chrome.storage.local.clear()")
        panel.reload()
        panel.wait_for_load_state()
        panel.wait_for_timeout(500)
        clock = lambda: time.time()

        # 1. Setup: paste a key, it gets checked, Start appears.
        rec = Recorder(ctx, panel, "setup")
        panel.wait_for_timeout(1200)
        marks["setup_type"] = clock()
        panel.click("#key")
        panel.keyboard.type("AIzaSyD4demo7Kq2Ld9Xw3Vn8Rt5Pz1Mb6Hc0Jf", delay=28)  # a made-up key, the stand-in accepts it
        panel.wait_for_timeout(400)
        marks["setup_check"] = clock()
        panel.click("#check-key")
        panel.wait_for_selector("#start:visible")
        marks["setup_ready"] = clock()
        panel.wait_for_timeout(1500)
        tracks["setup"] = rec.stop()

        # 2. A full run on the practice quiz, recording both the quiz tab and the panel.
        tab.bring_to_front()
        panel.check("#auto")
        # Wall-clock time of every answer card, so captions and sounds can land on them.
        panel.evaluate("""() => { window.__cards = []; new MutationObserver(m => { for (const r of m) for (const n of r.addedNodes)
          if (n.tagName === 'ARTICLE') window.__cards.push({t: Date.now() / 1000, q: n.querySelector('.q')?.textContent,
            a: n.querySelector('.a')?.textContent}); }).observe(document.getElementById('log'), {childList: true}); }""")
        rq, rp = Recorder(ctx, tab, "run_quiz"), Recorder(ctx, panel, "run_panel")
        tab.wait_for_timeout(1000)
        marks["run_start"] = clock()
        panel.click("#start")
        panel.wait_for_selector("#start:visible", timeout=120000)
        marks["run_done"] = clock()
        tab.wait_for_timeout(2000)
        tracks["run_quiz"], tracks["run_panel"] = rq.stop(), rp.stop()
        cards = panel.evaluate("() => window.__cards")
        panel.screenshot(path=str(OUT / "panel_done.png"))
        ctx.close()
    shutil.rmtree(ext / "dist-test", ignore_errors=True)
    (OUT / "footage.json").write_text(json.dumps({"marks": marks, "tracks": tracks, "cards": cards}, indent=1))
    print({k: len(v) for k, v in tracks.items()}, {k: round(v - marks["setup_type"], 2) for k, v in marks.items()})


if __name__ == "__main__":
    main()
