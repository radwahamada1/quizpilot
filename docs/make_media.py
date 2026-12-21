"""Records the README images: a demo GIF of a real run (real Gemini, needs .gemini-key) and panel screenshots.

    cd extension && node build.mjs --live && node build.mjs
    python docs/make_media.py
"""
import io, pathlib, shutil, subprocess, sys, tempfile, threading, time
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import platforms  # noqa: E402

OUT = ROOT / "docs" / "media"
KEY = (ROOT / ".gemini-key").read_text(encoding="utf-8-sig").strip()
QW, PW, H = 900, 380, 640
FONT = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", 15)


def shot(page, w, h):
    return Image.open(io.BytesIO(page.screenshot(type="png"))).convert("RGB").resize((w, h))


def frame(quiz, panel, caption):
    f = Image.new("RGB", (QW + PW + 30, H + 64), (24, 24, 27))
    f.paste(quiz, (10, 10)); f.paste(panel, (QW + 20, 10))
    d = ImageDraw.Draw(f)
    d.rounded_rectangle((10, H + 20, QW + PW + 20, H + 54), 8, fill=(232, 85, 61))
    d.text(((QW + PW + 30) // 2, H + 37), caption, font=FONT, fill="white", anchor="mm")
    return f


def main():
    srv = platforms.serve(); threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    frames, tmp = [], tempfile.mkdtemp(dir=ROOT / ".tmp")
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(tmp, channel="chrome", headless=True, viewport={"width": QW, "height": H},
            ignore_default_args=["--disable-extensions"], args=["--enable-unsafe-extension-debugging"])
        live = ctx.browser.new_browser_cdp_session().send("Extensions.loadUnpacked", {"path": str(ROOT / "extension/dist-live")})["id"]
        quiz = ctx.new_page(); quiz.goto(base + "/long")
        sw = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker")
        tid = sw.evaluate("async (u) => (await chrome.tabs.query({})).filter(t => t.url === u).at(-1).id", quiz.url)
        with ctx.expect_page() as info:
            sw.evaluate("(id) => chrome.windows.create({url: `panel.html?tab=${id}`, type: 'popup', width: 380, height: 640})", tid)
        panel = info.value; panel.set_viewport_size({"width": PW, "height": H}); panel.wait_for_load_state()
        panel.evaluate("(k) => chrome.storage.local.set({apiKey: k, lang: 'en', search: true, lastRun: null})", KEY)
        panel.reload(); panel.wait_for_load_state(); panel.wait_for_timeout(400)
        for _ in range(4): frames.append((frame(shot(quiz, QW, H), shot(panel, PW, H), "1  Open a practice quiz and click the Quizpilot button"), 500))
        panel.check("#auto"); panel.click("#start"); t0 = time.time()
        while time.time() - t0 < 180:
            done = panel.locator("#start").is_visible()
            n = panel.locator("#log article").count()
            cap = "3  Done. Every answer is checked, explained and saved" if done else \
                  "2  It reads the page, answers, scrolls and checks each click" if n == 0 else f"2  Answered {n} so far, each with its reason"
            frames.append((frame(shot(quiz, QW, H), shot(panel, PW, H), cap), 250))
            if done: break
            time.sleep(0.15)
        quiz.evaluate("scrollTo(0, 0)")
        for _ in range(10): frames.append((frame(shot(quiz, QW, H), shot(panel, PW, H), "3  Done. Every answer is checked, explained and saved"), 400))
        ctx.close()
    srv.shutdown()

    work = pathlib.Path(tempfile.mkdtemp(dir=ROOT / ".tmp"))
    lines = []
    for i, (im, ms) in enumerate(frames):
        im.save(work / f"{i:04}.png"); lines += [f"file '{i:04}.png'", f"duration {ms / 1000}"]
    lines.append(f"file '{len(frames) - 1:04}.png'")
    (work / "list.txt").write_text("\n".join(lines))
    gif = OUT / "demo.gif"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "list.txt", "-vf",
                    "fps=8,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=bayer:bayer_scale=4",
                    str(gif)], cwd=work, check=True)
    frames[-1][0].save(OUT / "result.png")
    shutil.rmtree(work); shutil.rmtree(tmp, ignore_errors=True)
    print("demo.gif", gif.stat().st_size // 1024, "KB,", len(frames), "frames")


def panels():
    """Setup screen, and a finished run in English and Arabic, from the normal build."""
    tmp = tempfile.mkdtemp(dir=ROOT / ".tmp")
    items = [{"question": "What is the result of adding two vectors?", "answer": "A vector", "confidence": 0.98,
              "reasoning": "Adding two vectors gives another vector with the same number of components.", "ok": True, "note": "", "sources": []},
             {"question": "Which distribution describes counts of rare events?", "answer": "Poisson", "confidence": 0.95,
              "reasoning": "The Poisson distribution models how many rare events happen in a fixed interval.", "ok": True, "note": "", "sources": []}]
    ar = [{"question": "ما ناتج جمع متجهين؟", "answer": "متجه", "confidence": 0.98, "reasoning": "جمع متجهين يعطي متجهًا له عدد المركبات نفسه.", "ok": True, "note": "", "sources": []},
          {"question": "أي توزيع يصف عدد الأحداث النادرة؟", "answer": "توزيع بواسون", "confidence": 0.95, "reasoning": "يصف توزيع بواسون عدد الأحداث النادرة في فترة محددة.", "ok": True, "note": "", "sources": []}]
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(tmp, channel="chrome", headless=True, viewport={"width": 380, "height": 640},
            ignore_default_args=["--disable-extensions"], args=["--enable-unsafe-extension-debugging"])
        ext = ctx.browser.new_browser_cdp_session().send("Extensions.loadUnpacked", {"path": str(ROOT / "extension/dist")})["id"]
        pg = ctx.new_page(); pg.goto(f"chrome-extension://{ext}/panel.html?tab=1"); pg.wait_for_load_state()
        for name, state in [("setup", {"lang": "en"}),
                            ("panel-en", {"apiKey": "AIzaSyD4demo7Kq2Ld9Xw3Vn8Rt5Pz1Mb6Hc0Jf", "lang": "en", "lastRun": {"when": int(time.time() * 1000), "title": "Quiz", "url": "https://example.org/", "result": "Done. You scored 10 out of 10.", "items": items}}),
                            ("panel-ar", {"apiKey": "AIzaSyD4demo7Kq2Ld9Xw3Vn8Rt5Pz1Mb6Hc0Jf", "lang": "ar", "lastRun": {"when": int(time.time() * 1000), "title": "Quiz", "url": "https://example.org/", "result": "انتهى. حصلت على 10 من 10.", "items": ar}})]:
            pg.evaluate("() => chrome.storage.local.clear()"); pg.evaluate("(s) => chrome.storage.local.set(s)", state)
            pg.reload(); pg.wait_for_load_state(); pg.wait_for_timeout(300)
            pg.screenshot(path=str(OUT / f"{name}.png"))
        ctx.close()
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copy(ROOT / "extension/src/icons/icon128.png", OUT / "logo.png")


if __name__ == "__main__":
    panels()
    if "--no-demo" not in sys.argv:
        main()
