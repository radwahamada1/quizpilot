"""Quizpilot on copies of Google Forms, Microsoft Forms and Moodle quiz pages (see platforms.py).

The stand-in for Gemini only sees what the extension sends: page text and the numbered list of controls. If a
platform's markup hides a control, labels it badly or breaks a click, the run fails here.
"""
import json
import re

import pytest

import platforms
from test_extension import act, api, decide, ext, start, status  # noqa: F401  (fixtures)

R = r"^\[(\d+)\] (\w+) (?:(\"(?:[^\"\\]|\\.)*\")|\(no text[^)]*\))(.*)$"

ANSWERS = {  # keyword on the page -> how a careful person would answer
    "gforms": [("Red Planet", "radio", "Mars"), ("mammals", "check", ["Dolphin", "Bat"]),
               ("boiling point", "dropdown", "100 °C"), ("continents", "type", "7")],
    "msforms": [("largest ocean", "radio", "Pacific"), ("confident", "radio", "4 Star"), ("Romeo", "type", "Shakespeare"),
                ("prime numbers", "check", ["2", "7"]), ("blue and yellow", "dropdown", "Green")],
    "moodle": [("Red Planet", "radio", "Mars"), ("boils at 100", "radio", "True"), ("continents", "type", "7"),
               ("chemical formula", "select", "H2O")],
}
NEXT = ["Next", "Next page", "Submit all and finish", "Finish attempt ...", "Submit"]
FINISHED = ["Your response has been recorded", "Your response was submitted", "Attempt review"]
SEEN = []


def controls(text):
    out = []
    for n, role, label, rest in re.findall(R, text, re.M):
        out.append(dict(n=int(n), role=role, label=json.loads(label) if label else "", off="(off screen)" in rest,
                        selected=" selected" in f" {rest}" and "not selected" not in rest,
                        value=(re.search(r'value=("(?:[^"\\]|\\.)*")', rest) or [None, '""'])[1]))
    for c in out:
        c["value"] = json.loads(c["value"])
        c["bare"] = re.sub(r"^[a-d]\.\s*", "", c["label"])  # Moodle's "a. " numbering
    return out


def solver(site):
    def answer(text, searched):
        SEEN.append(text)
        page = text.split("<controls>")[0]
        if any(p in page for p in FINISHED):
            return decide("complete", reasoning="finished")
        cs = controls(text)
        acts, opener, asked = [], None, []
        for word, kind, want in ANSWERS[site]:
            if word not in page:
                continue
            if kind in ("radio", "check"):
                wants = [want] if kind == "radio" else want
                for w in wants:
                    c = next((c for c in cs if c["role"] in ("radio", "checkbox") and c["bare"] == w), None)
                    assert c, f"{site}: no control for {w!r}\n{text}"
                    if not c["selected"]:
                        acts.append(act("click", c["n"]))
                        asked.append(word)
            elif kind == "type":
                boxes = [c for c in cs if c["role"] == "text"]
                c = next((c for c in boxes if word in c["label"]), None) or next((c for c in boxes if not c["value"]), None)
                assert c or any(b["value"] == want for b in boxes), f"{site}: no text box for {word!r}\n{text}"
                if c and c["value"] != want:
                    acts.append(act("type", c["n"], want))
                    asked.append(word)
            elif kind == "select":
                c = next(c for c in cs if c["role"] == "select")
                if c["value"] != want:
                    acts.append(act("select", c["n"], want))
                    asked.append(word)
            elif kind == "dropdown":
                option = next((c for c in cs if c["role"] == "option" and c["label"] == want), None)
                if option and option["selected"]:
                    continue
                if option:
                    acts.append(act("click", option["n"]))
                    asked.append(word)
                elif want not in page:
                    opener = next((c for c in cs if word in c["label"] and c["role"] in ("button", "option")), None)
                    assert opener, f"{site}: no dropdown for {word!r}\n{text}"
        if opener:  # opening a list changes the controls, so it goes last
            acts.append(act("click", opener["n"]))
        if acts:
            return decide("question", acts, question=", ".join(asked) or "opening a list", answer="scripted")
        buttons = [c for c in cs if c["label"] in NEXT]
        for label in NEXT:
            pick = [c for c in buttons if c["label"] == label and c["role"] == "button"] or [c for c in buttons if c["label"] == label]
            if pick:
                return decide("navigate", [act("click", pick[-1]["n"])])  # the last one: Moodle's dialog button
        return decide("blocked", reasoning=f"nothing to do:\n{text}")
    return answer


def long_solver(log):
    """Answers only what is on screen, scrolls down, skips question 3 the first time, then presses Submit.
    Quizpilot must refuse that Submit, and the solver then has to scroll back up to the skipped question."""
    key = {o: n for n, (_, _, o) in enumerate(platforms.LONG_Q, 1)}
    state = {"skip": True}

    def answer(text, searched):
        SEEN.append(text)
        page = text.split("<controls>")[0]
        if "You scored" in page:
            return decide("complete", reasoning=re.search(r"You scored[^<]*", page).group(0))
        cs = controls(text)
        picks = [c for c in cs if c["role"] == "radio" and c["label"] in key and not c["selected"] and not c["off"]
                 and not (state["skip"] and key[c["label"]] == 3)]
        if picks:
            qs = [dict(question=f"Question {key[c['label']]}", answer=c["label"], confidence=0.95, reasoning="scripted") for c in picks]
            log.append(("answer", [key[c["label"]] for c in picks]))
            return decide("question", [act("click", c["n"]) for c in picks], question=qs[0]["question"],
                          answer=qs[0]["answer"], confidence=0.95, more=qs[1:])
        if "More of the page is below" in text:
            log.append(("scroll", "down"))
            return decide("navigate", [dict(act("scroll"), direction="down")])
        if "Still unanswered on this page" in text and not state["skip"]:
            log.append(("scroll", "top"))
            return decide("navigate", [dict(act("scroll"), direction="top")])
        submit = next(c for c in cs if c["label"] == "Submit Quiz")
        log.append(("submit", None))
        state["skip"] = False  # the next screens should say what is still blank
        return decide("navigate", [dict(act("click", submit["n"]), is_final_submission=True)])
    return answer


def open_panel(ext, url):
    tab = ext.new_page()
    tab.goto(url)
    sw = ext.service_workers[0] if ext.service_workers else ext.wait_for_event("serviceworker")
    tab_id = sw.evaluate("async (u) => (await chrome.tabs.query({})).filter(t => t.url === u).at(-1).id", tab.url)
    with ext.expect_page() as info:
        sw.evaluate("(id) => chrome.windows.create({url: `panel.html?tab=${id}`, type: 'popup', width: 420, height: 800})", tab_id)
    panel = info.value
    panel.wait_for_load_state()
    panel.evaluate("() => chrome.storage.local.set({apiKey: 'test-key', lang: 'en'})")
    panel.reload()
    panel.wait_for_load_state()
    return tab, panel


def test_long_single_page(ext, api, sites):
    """Every question on one long page: it scrolls down, is stopped from submitting with a blank question,
    scrolls back up to it, answers it, and only then submits."""
    log = []
    api.reset()
    api.override = long_solver(log)
    SEEN.clear()
    tab, panel = open_panel(ext, sites.url + "/long")
    panel.check("#auto")
    panel.click("#start")
    panel.wait_for_selector("#start:visible", timeout=120000)
    result, cards = status(panel), panel.locator("#log article").count()
    panel.close()
    tab.close()
    assert result.startswith("Done. You scored 10 out of 10"), f"{result}\n{log}\n{SEEN[0][-2500:]}"
    assert ("scroll", "down") in log and ("scroll", "top") in log
    first_submit = log.index(("submit", None))
    assert ("answer", [3]) in log[first_submit:], log  # went back for the skipped one
    assert any("Still unanswered on this page:\n- 3. What is the determinant" in t for t in SEEN), "the refused Submit should name question 3"
    assert sum(1 for k in log if k == ("submit", None)) == 2  # one refused, one accepted
    assert cards == 10  # every question answered gets its own card, also several per step


@pytest.fixture(scope="module")
def sites():
    s = platforms.serve()
    s.url = start(s)
    yield s
    s.shutdown()


@pytest.mark.parametrize("site,path", [("gforms", "/gforms"), ("msforms", "/msforms"), ("moodle", "/moodle/attempt?page=0")])
def test_platform(ext, api, sites, site, path):
    api.reset()
    api.override = solver(site)
    SEEN.clear()
    tab = ext.new_page()
    tab.goto(sites.url + path)
    sw = ext.service_workers[0] if ext.service_workers else ext.wait_for_event("serviceworker")
    tab_id = sw.evaluate("async (u) => (await chrome.tabs.query({})).filter(t => t.url === u).at(-1).id", tab.url)
    with ext.expect_page() as info:
        sw.evaluate("(id) => chrome.windows.create({url: `panel.html?tab=${id}`, type: 'popup', width: 420, height: 800})", tab_id)
    panel = info.value
    panel.wait_for_load_state()
    panel.evaluate("() => chrome.storage.local.set({apiKey: 'test-key', lang: 'en'})")
    panel.reload()
    panel.wait_for_load_state()
    panel.check("#auto")
    panel.click("#start")
    panel.wait_for_selector("#start:visible", timeout=120000)
    result = status(panel)
    panel.close()
    tab.close()
    assert result.startswith("Done."), f"{result}\n\nlast page sent:\n{SEEN[-1] if SEEN else '-'}"
    assert site in sites.done
    assert platforms.score(sites, site) == {k: True for k in platforms.CORRECT[site]}, sites.got[site]
