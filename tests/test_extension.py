"""Loads the built extension in a real browser and runs it on the local quiz. Only the Gemini API is a stand-in."""
import base64
import io
import json
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from PIL import Image
from playwright.sync_api import expect, sync_playwright

from rtask.demo import serve

EXT = Path(__file__).resolve().parent.parent / "extension"


def act(kind, element=None, value=None):
    return dict(kind=kind, element=element, value=value, is_final_submission=False)


def decide(status, actions=(), **kw):
    return {**dict(status=status, question="", reasoning="scripted", answer="", confidence=1.0, needs_search=False,
                   restriction_notice=None, actions=list(actions)), **kw}


def scripted(text, searched):
    """Answers the demo quiz from what the extension sent: page text and numbered controls."""
    if "Results" in text:
        return decide("complete", reasoning=re.search(r"You scored.*", text).group(0))
    controls = [(int(n), role, rest) for n, role, rest in re.findall(r"^\[(\d+)\] (\w+) ?(.*)$", text, re.M)]
    by = lambda label: next(n for n, _, rest in controls if rest.startswith(json.dumps(label)))
    role = lambda r: [n for n, x, _ in controls if x == r]
    q = {"capital": lambda: [act("click", by("Canberra"))],
         "three sides": lambda: [act("click", role("radio")[1])],
         "chart": lambda: [act("click", by("Wed"))],
         "prime": lambda: [act("click", by("2")), act("click", by("7"))],
         "formula": lambda: [act("select", role("select")[0], "H2O")],
         "divided": lambda: [act("type", role("text")[0], "12")]}
    nxt = [act("click", n) for n, _, rest in controls if rest.startswith(('"Next"', '"Submit quiz"'))]
    for word, acts in q.items():
        if word in text:
            if word == "capital" and nxt:
                return decide("navigate", nxt)
            return decide("question", acts() + nxt, question=word, answer=word, needs_search=word == "chart" and not searched)
    return decide("navigate", [act("click", 1)])


class Api(ThreadingHTTPServer):
    def __init__(self):
        self.reset()
        super().__init__(("127.0.0.1", 0), self.Handler)

    def reset(self):
        self.requests, self.override, self.status = [], None, 200
        self.models = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]  # what the key check lists
        self.check_reply = None    # (status, payload), "drop" (connection cut) or "slow" (never answers in time)
        self.post_reply = None     # body -> (status, payload) or None, to fake errors during a run

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def reply(self, status, payload):
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self.server.requests.append(({k.lower(): v for k, v in self.headers.items()}, self.path))
            how = self.server.check_reply
            if how == "drop":
                self.connection.close()
                return
            if how == "slow":
                time.sleep(12)
                return
            self.reply(*(how or (200, {"models": [{"name": f"models/{m}"} for m in self.server.models]})))

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.server.requests.append(({k.lower(): v for k, v in self.headers.items()}, body))
            fake = self.server.post_reply and self.server.post_reply(body)
            if fake == "slow":
                time.sleep(12)
                return
            if fake:
                self.reply(*fake)
                return
            parts = [c.get("text", "") for c in body["input"]]
            if "tools" in body:
                content = [{"type": "text", "text": "found", "annotations": [
                    {"type": "url_citation", "url": "https://example.org/s", "title": "Source", "start_index": 0, "end_index": 5}]}]
            else:
                d = (self.server.override or scripted)(parts[1], "<web_findings>" in parts[-1])
                content = [{"type": "text", "text": json.dumps(d)}]
            reply = {"id": "i", "status": "completed", "steps": [{"type": "model_output", "content": content}],
                     "usage": {"total_tokens": 1}}
            if self.server.status != 200:
                reply = [{"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.",
                                   "status": "INVALID_ARGUMENT"}}]
            self.reply(self.server.status, reply)


def start(server):
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_address[1]}"


@pytest.fixture(scope="module")
def api():
    s = Api()
    s.url = start(s)
    yield s
    s.shutdown()


@pytest.fixture(scope="module")
def quiz():
    s = serve()
    s.url = start(s)
    yield s
    s.shutdown()


@pytest.fixture(scope="module")
def ext(api, tmp_path_factory):
    subprocess.run(["node", "build.mjs", "--test", api.url], cwd=EXT, check=True, capture_output=True)
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            str(tmp_path_factory.mktemp("profile")), channel="chrome", headless=True,
            viewport={"width": 1000, "height": 800}, ignore_default_args=["--disable-extensions"],
            args=["--enable-unsafe-extension-debugging"])
        ext_id = ctx.browser.new_browser_cdp_session().send("Extensions.loadUnpacked", {"path": str(EXT / "dist-test")})["id"]
        ctx.ext_id = ext_id
        yield ctx
        ctx.close()


@pytest.fixture
def run(ext, quiz, api):
    api.reset()
    opened = []

    def go(path="/", key="test-key", auto=True, wait=True):
        tab = ext.new_page()
        opened.append(tab)
        tab.goto(quiz.url + path)
        # The panel opens in a window of its own, so the quiz stays the front tab of its window, as with the side panel.
        sw = ext.service_workers[0] if ext.service_workers else ext.wait_for_event("serviceworker")
        tab_id = sw.evaluate("async (u) => (await chrome.tabs.query({})).filter(t => t.url === u).at(-1).id", tab.url)
        with ext.expect_page() as info:
            sw.evaluate("(id) => chrome.windows.create({url: `panel.html?tab=${id}`, type: 'popup', width: 420, height: 800})", tab_id)
        panel = info.value
        opened.append(panel)
        panel.wait_for_load_state()
        panel.evaluate("(k) => k ? chrome.storage.local.set({apiKey: k}) : chrome.storage.local.clear()", key)
        panel.reload()  # the panel decides between setup and the Start screen when it opens
        panel.wait_for_load_state()
        if auto:
            panel.check("#auto")
        panel.click("#start")
        if wait:
            panel.wait_for_selector("#start:visible", timeout=90000)
        return tab, panel

    yield go
    for pg in opened:
        if not pg.is_closed():
            pg.close()


def status(panel):
    return panel.inner_text("#status")


def test_solves_the_whole_quiz(run, api):
    tab, panel = run()
    assert status(panel) == "Done. You scored 6 out of 6."
    assert panel.inner_text("#count") == "6 answered"
    panel.screenshot(path=str(EXT / "dist-test" / "panel.png"))
    assert panel.locator("article").count() == 6 and panel.locator("article.failed").count() == 0
    assert panel.locator("article a").get_attribute("href") == "https://example.org/s"
    assert tab.locator("#rtask-marks").count() == 0
    headers, body = api.requests[0]
    assert headers["x-goog-api-key"] == "test-key" and body["model"] == "gemini-3.5-flash-lite"
    assert "api-revision" not in headers  # Google blocks browser requests carrying it
    assert body["response_format"]["mime_type"] == "application/json" and body["input"][0]["mime_type"] == "image/jpeg"
    assert "temperature" not in json.dumps(body)


def test_screenshot_shows_the_quiz_with_numbers(run, api):
    run("/q/2")
    image = api.requests[0][1]["input"][0]
    px = Image.open(io.BytesIO(base64.b64decode(image["data"]))).convert("RGB")
    colours = {c for _, c in px.getcolors(1 << 24)}
    near = lambda want: any(all(abs(a - b) < 30 for a, b in zip(c, want)) for c in colours)
    assert near((0x44, 0x88, 0xAA)) and near((220, 0, 90))  # the shapes, and the number tags


def test_asks_before_final_submit(run, quiz):
    quiz.answers.clear()
    _, panel = run("/q/6", auto=False, wait=False)
    panel.wait_for_selector("#ask:visible")
    assert "Submit quiz" in panel.inner_text("#ask-text") and "q6" not in quiz.answers
    panel.click("#no")
    panel.wait_for_selector("#start:visible")
    assert "Stopped before" in status(panel) and "q6" not in quiz.answers


@pytest.mark.parametrize("path,word", [("/proctored", "proctored"), ("/no-ai", "AI is not permitted"), ("/exam", "Final Exam")])
def test_exam_pages_never_reach_claude(run, api, path, word):
    _, panel = run(path)
    assert word in status(panel) and "won't answer" in status(panel)
    assert api.requests == []


def test_notice_only_claude_can_read_stops_it(run, api):
    api.override = lambda *_: decide("question", [act("click", 1)], restriction_notice="ممنوع استخدام الذكاء الاصطناعي")
    tab, panel = run("/q/1")
    assert "won't answer" in status(panel) and tab.locator("input:checked").count() == 0


def test_late_notice_stops_it(run, api):
    _, panel = run("/late-notice")
    assert "proctored" in status(panel) and len(api.requests) == 1


@pytest.mark.parametrize("path,word", [("/outside-link", "another site"), ("/outside-script", "left the site"),
                                       ("/buy", "never press"), ("/dead", "no visible effect")])
def test_stops_at_dead_ends(run, path, word):
    _, panel = run(path)
    assert word in status(panel)


def test_invented_control_is_rejected(run, api):
    api.override = lambda *_: decide("question", [act("click", 999)], question="x")
    _, panel = run("/q/1")
    assert "does not exist" in status(panel) and panel.inner_text("#count") == "0 answered"


def test_stop_button(run, api):
    gate = threading.Event()
    api.override = lambda *a: (gate.wait(20), scripted(*a))[1]
    _, panel = run(wait=False)
    expect(panel.locator("#status")).to_contain_text("Working on question 1")
    panel.click("#stop")
    panel.wait_for_selector("#start:visible", timeout=5000)
    gate.set()
    assert status(panel) == "Stopped."


def test_pauses_while_another_tab_is_in_front(run, ext, api):
    tab, panel = run("/q/2", wait=False)
    other = ext.new_page()
    expect(panel.locator("#status")).to_contain_text("Paused", timeout=20000)
    n = len(api.requests)
    tab.bring_to_front()
    panel.wait_for_selector("#start:visible", timeout=60000)
    other.close()
    assert len(api.requests) > n and status(panel).startswith("Done.")


def test_real_toolbar_click_with_shipped_permissions(api, quiz, tmp_path, ext):
    """Press the toolbar button itself. Access to the quiz must come from that click alone."""
    api.reset()
    subprocess.run(["node", "build.mjs", "--test", api.url, "--shipped-permissions"], cwd=EXT, check=True, capture_output=True)
    cdp = ext.browser.new_browser_cdp_session()
    ext_id = cdp.send("Extensions.loadUnpacked", {"path": str(EXT / "dist-test-click")})["id"]
    tab = ext.new_page()
    tab.goto(quiz.url.replace("127.0.0.1", "localhost") + "/")  # the only granted host is the stand-in API's, 127.0.0.1
    tabs = cdp.send("Target.getTargets", {"filter": [{"type": "tab"}]})["targetInfos"]
    target = next(t["targetId"] for t in tabs if t["url"] == tab.url)
    sw = next((w for w in ext.service_workers if ext_id in w.url), None) or ext.wait_for_event(
        "serviceworker", lambda w: ext_id in w.url)
    read = "(id) => chrome.scripting.executeScript({target: {tabId: id}, func: () => 1}).then(() => 'ok', e => e.message)"
    tab_id = sw.evaluate("async () => (await chrome.tabs.query({active: true, lastFocusedWindow: true}))[0].id")
    assert "Cannot access" in sw.evaluate(read, tab_id)  # no access before the click
    cdp.send("Extensions.triggerAction", {"id": ext_id, "targetId": target})
    for _ in range(100):
        panels = [t["url"] for t in cdp.send("Target.getTargets", {"filter": [{}]})["targetInfos"] if f"{ext_id}/panel.html" in t["url"]]
        if panels:
            break
        tab.wait_for_timeout(50)
    assert set(panels) == {f"chrome-extension://{ext_id}/panel.html?tab={tab_id}"}
    assert sw.evaluate(read, tab_id) == "ok"
    # Playwright can't press buttons in a side panel, so use the same page in a window, with the same access.
    with ext.expect_page() as info:
        sw.evaluate("(id) => chrome.windows.create({url: `panel.html?tab=${id}`, type: 'popup', width: 420, height: 800})", tab_id)
    panel = info.value
    panel.wait_for_load_state()
    panel.evaluate("() => chrome.storage.local.set({apiKey: 'k'})")
    panel.reload()
    panel.wait_for_load_state()
    panel.check("#auto")
    panel.click("#start")
    panel.wait_for_selector("#start:visible", timeout=90000)
    assert status(panel) == "Done. You scored 6 out of 6."


def test_shipped_build_asks_for_no_site_access():
    subprocess.run(["node", "build.mjs"], cwd=EXT, check=True, capture_output=True)
    m = json.loads((EXT / "dist" / "manifest.json").read_text())
    assert m["host_permissions"] == ["https://generativelanguage.googleapis.com/*"]
    assert "activeTab" in m["permissions"] and "tabs" not in m["permissions"]
