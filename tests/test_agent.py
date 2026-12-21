"""Runs the real loop in headless Chrome against the local quiz. Only the model is scripted."""
import json
import threading

import pytest
from playwright.sync_api import sync_playwright

from rtask.__main__ import open_browser
from rtask.agent import Agent
from rtask.demo import serve
from rtask.permissions import Policy, Site
from rtask.solver import Action, Decision, Research


def act(kind, element=None, value=None, final=False):
    return Action(kind=kind, element=element, value=value, is_final_submission=final)


def decision(status="navigate", actions=(), **kw):
    base = dict(question="", reasoning="scripted", answer="", confidence=1.0, needs_search=False,
                restriction_notice=None)
    return Decision(status=status, actions=list(actions), **{**base, **kw})


class Scripted:
    """Answers the demo quiz by label, and presses whatever else moves the task on."""

    def __init__(self, override=None):
        self.override, self.searched, self.seen = override, [], []

    def find(self, obs, label):
        return next(e for e in obs.elements if e.label == label)

    def decide(self, obs, history, research):
        self.seen.append(obs)
        if self.override:
            return self.override(obs, history, research)
        if "Results" in obs.text:
            return decision("complete", reasoning=obs.text)
        pick = lambda *ls: [act("click", self.find(obs, l).id) for l in ls]
        q = {"capital": lambda: pick("Canberra"),
             "three sides": lambda: [act("click", [e for e in obs.elements if e.role == "radio"][1].id)],
             "chart": lambda: pick("Wed"),
             "prime": lambda: pick("2", "7"),
             "formula": lambda: [act("select", next(e for e in obs.elements if e.role == "select").id, "H2O")],
             "divided": lambda: [act("type", next(e for e in obs.elements if e.role == "text").id, "12")]}
        for word, acts in q.items():
            if word in obs.text:
                nxt = [act("click", e.id) for e in obs.elements if e.label in ("Next", "Submit quiz")]
                done = word == "capital" and any(e.checked for e in obs.elements)
                if done:
                    return decision(actions=nxt)
                need = word == "chart" and not research
                return decision("question", acts() + nxt, question=word, answer=word, needs_search=need)
        return decision(actions=[act("click", obs.elements[0].id)])

    def research(self, obs, question):
        self.searched.append(question)
        return Research(notes="n", sources=[{"url": "https://example.org", "title": "t"}])


@pytest.fixture(scope="module")
def pw():
    with sync_playwright() as p:
        yield p


@pytest.fixture(scope="module")
def browser(pw):
    b = pw.chromium.launch(channel="chrome", headless=True)
    yield b
    b.close()


@pytest.fixture
def quiz():
    s = serve()
    threading.Thread(target=s.serve_forever, daemon=True).start()
    s.url = f"http://127.0.0.1:{s.server_address[1]}"
    yield s
    s.shutdown()
    s.server_close()


@pytest.fixture
def go(browser, quiz, tmp_path):
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})

    def run(path="/", solver=None, final=True, **kw):
        solver = solver or Scripted()
        policy = Policy([Site(quiz.url, "test quiz", allow_final_submit=final)])
        agent = Agent(ctx, policy, solver, tmp_path, verify_timeout=1.5, say=lambda *_: None, **kw)
        r = agent.run(quiz.url + path if path.startswith("/") else path)
        r.log = [json.loads(x) for x in (agent.dir / "log.jsonl").read_text(encoding="utf-8").splitlines()]
        r.solver, r.agent = solver, agent
        return r

    yield run
    ctx.close()


def test_solves_every_format_without_help(go, quiz):
    r = go()
    assert r.status == "complete", r.reason
    assert "6 out of 6" in r.reason
    assert len(r.answered) == 6
    assert r.solver.searched == ["chart"]
    assert next(a for a in r.answered if a["question"] == "chart")["sources"][0]["url"] == "https://example.org"
    assert all(e["verified"] for e in r.log if e["event"] == "actions")
    assert list(r.agent.dir.glob("*.png"))


def test_stops_before_final_submit_unless_enabled(go, quiz):
    r = go(final=False)
    assert r.status == "halted" and "Submit quiz" in r.reason
    assert "q6" not in quiz.answers and len(quiz.answers) == 5


@pytest.mark.parametrize("path,word", [("/proctored", "proctored"), ("/no-ai", "AI is not permitted"),
                                       ("/exam", "Final Exam")])
def test_exam_pages_are_refused_before_the_model_sees_them(go, path, word):
    r = go(path)
    assert r.status == "halted" and word in r.reason
    assert r.solver.seen == []


def test_unlisted_site_is_never_opened(go, quiz):
    r = go(quiz.url.replace("127.0.0.1", "localhost") + "/")
    assert r.status == "halted" and "not a permitted site" in r.reason
    assert r.solver.seen == [] and r.agent.page is None


def test_redirect_to_unlisted_site_halts_unread(go):
    r = go("/redirect")
    assert r.status == "halted" and "not a permitted site" in r.reason and r.solver.seen == []


@pytest.mark.parametrize("path", ["/outside-link", "/outside-script", "/outside-tab"])
def test_leaving_the_site_mid_run_halts(go, path):
    r = go(path)
    assert r.status == "halted" and "not a permitted site" in r.reason
    assert len(r.solver.seen) == 1


def test_follows_new_tab_on_same_site(go):
    r = go("/new-tab")
    assert r.status == "complete" and len(r.answered) == 6


def test_notice_appearing_mid_run_halts(go):
    r = go("/late-notice")
    assert r.status == "halted" and "proctored" in r.reason and len(r.solver.seen) == 1


def test_notice_only_the_model_can_read_halts(go):
    s = Scripted(lambda *_: decision("question", [act("click", 1)], restriction_notice="ممنوع استخدام الذكاء الاصطناعي"))
    r = go("/q/1", s)
    assert r.status == "halted" and "assessment restriction" in r.reason
    assert not [e for e in r.log if e["event"] == "actions"]


def test_button_without_effect_is_not_reported_as_success(go):
    r = go("/dead")
    assert r.status == "halted" and "no visible effect" in r.reason
    assert not any(e["verified"] for e in r.log if e["event"] == "actions")


def test_invented_control_is_rejected(go):
    r = go("/q/1", Scripted(lambda *_: decision("question", [act("click", 999)])))
    assert r.status == "halted" and "does not exist" in r.reason and r.answered == []


def test_never_presses_buy(go):
    r = go("/buy")
    assert r.status == "halted" and "Buy now" in r.reason


def test_scrolls_tall_pages(go):
    def script(obs, *_):
        if any(e.checked for e in obs.elements):
            return decision("complete")
        return decision("navigate", [act("scroll")]) if obs.can_scroll else decision("question", [act("click", 1)])
    r = go("/tall", Scripted(script))
    assert r.status == "complete" and r.steps > 5


def test_persistent_profile_launch(pw, quiz, tmp_path):
    """The persistent-profile launch the command line uses."""
    ctx = open_browser(pw, "chrome", tmp_path / "profile", headless=True)
    policy = Policy([Site(quiz.url, "test quiz", allow_final_submit=True)])
    r = Agent(ctx, policy, Scripted(), tmp_path / "runs", say=lambda *_: None).run(quiz.url + "/")
    ctx.close()
    assert r.status == "complete" and "6 out of 6" in r.reason
