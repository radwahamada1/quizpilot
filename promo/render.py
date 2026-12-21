"""Renders the promo: video.html frame by frame, the soundtrack from sound.py, muxed by ffmpeg into quizpilot-promo.mp4.

    python promo/capture.py              # record footage (once)
    python promo/render.py --stills 3 7 13 25 33 41 49   # check single frames
    python promo/render.py               # the full video
"""
import json
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
FPS, LENGTH = 30, 52.0


def open_page(p):
    b = p.chromium.launch(channel="chrome", headless=True, args=["--allow-file-access-from-files"])
    page = b.new_page(viewport={"width": 1920, "height": 1080})
    page.goto((HERE / "video.html").as_uri())
    page.evaluate("(d) => { DATA = d; }", json.loads((HERE / "footage" / "footage.json").read_text()))
    return b, page


def stills(times):
    with sync_playwright() as p:
        b, page = open_page(p)
        for t in times:
            page.evaluate("(t) => seek(t)", t)
            page.screenshot(path=str(HERE.parent / ".tmp" / f"still-{t:05.1f}.png"))
        b.close()


def video():
    sys.path.insert(0, str(HERE))
    import sound
    wav = HERE.parent / ".tmp" / "promo.wav"
    sound.write(wav, json.loads((HERE / "footage" / "footage.json").read_text()))
    out = HERE / "quizpilot-promo.mp4"
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS), "-c:v", "mjpeg", "-i", "-",
                           "-i", str(wav), "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p",
                           "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out)], stdin=subprocess.PIPE)
    with sync_playwright() as p:
        b, page = open_page(p)
        n = int(LENGTH * FPS)
        for i in range(n):
            page.evaluate("(t) => seek(t)", i / FPS)
            ff.stdin.write(page.screenshot(type="jpeg", quality=94))
            if i % 150 == 0:
                print(f"frame {i}/{n}", flush=True)
        b.close()
    ff.stdin.close()
    ff.wait()
    print("wrote", out, out.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    if "--stills" in sys.argv:
        stills([float(x) for x in sys.argv[sys.argv.index("--stills") + 1:]])
    else:
        video()
