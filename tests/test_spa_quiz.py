"""Runs the built extension on a second fake quiz with a different structure (see spa_quiz.py)."""
import json
import re

import pytest

import spa_quiz
from test_extension import act, api, decide, ext, start, status  # noqa: F401  (fixtures)

SEEN = []


def scripted(text, searched):
    """Stands in for Gemini: picks the right controls from the numbered list the extension sent."""
    SEEN.append(text)
    if "Results" in text:
        return decide("complete", reasoning=re.search(r"You scored.*", text).group(0))
    controls = [(int(n), role, rest) for n, role, rest in re.findall(r"^\[(\d+)\] (\w+) ?(.*)$", text, re.M)]
    find = lambda label: next((n for n, _, rest in controls if rest.startswith(json.dumps(label))), None)
    by = lambda label: find(label) or pytest.fail(f"no control {label!r} in:\n{text}")
    text_box = lambda: next(n for n, r, _ in controls if r == "text")
    for word in ("Continue", "Finish"):
        if find(word):
            return decide("navigate", [act("click", find(word))])
    check = [act("click", by("Check answer"))]
    qs = {"Pacific": lambda: [act("click", by("True"))],
          "planet is the largest": lambda: [act("click", by("Jupiter"))] if find("Jupiter") else [act("click", by("Choose a planet"))],
          "minutes": lambda: [act("type", text_box(), "120")],
          "capital city of Japan": lambda: [act("type", text_box(), "Tokyo")],
          "mammal": lambda: [act("click", by("Dolphin"))],
          "even number": lambda: [act("click", by("4")), act("click", by("8"))],
          "blue and yellow": lambda: [act("click", by("Green"))]}
    for word, acts in qs.items():
        if word in text:
            a = acts()
            if word == "planet is the largest" and not find("Jupiter"):
                return decide("navigate", a)  # opening the list is not an answer yet
            return decide("question", a + check, question=word, answer=word)
    pytest.fail(f"unknown page:\n{text}")


@pytest.fixture(scope="module")
def quiz():
    s = spa_quiz.serve()
    s.url = start(s)
    yield s
    s.shutdown()


def test_solves_the_single_page_quiz(ext, api, quiz):
    api.reset()
    api.override = scripted
    SEEN.clear()
    tab = ext.new_page()
    tab.goto(quiz.url + "/")
    sw = ext.service_workers[0] if ext.service_workers else ext.wait_for_event("serviceworker")
    tab_id = sw.evaluate("async (u) => (await chrome.tabs.query({})).filter(t => t.url === u).at(-1).id", tab.url)
    with ext.expect_page() as info:
        sw.evaluate("(id) => chrome.windows.create({url: `panel.html?tab=${id}`, type: 'popup', width: 420, height: 800})", tab_id)
    panel = info.value
    panel.wait_for_load_state()
    panel.evaluate("() => chrome.storage.local.set({apiKey: 'test-key'})")
    panel.reload()
    panel.wait_for_load_state()
    panel.check("#auto")
    panel.click("#start")
    panel.wait_for_selector("#start:visible", timeout=120000)
    print("\n\nSTATUS:", status(panel), "| answers the quiz got:", quiz.answers)
    print("\nLAST PAGE THE EXTENSION SAW:\n" + (SEEN[-1] if SEEN else "(none)"))
    assert quiz.answers == {"tf": "true", "planet": "Jupiter", "minutes": "120", "capital": "Tokyo",
                            "mammal": "Dolphin", "even": "4,8", "colour": "Green"}
    assert status(panel) == "Done. You scored 7 out of 7."
