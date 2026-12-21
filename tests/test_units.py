"""Permission rules, and the Claude request/response handling against a stubbed transport."""
import json

import anthropic
import httpx2
import pytest

from rtask.observe import Element, Observation
from rtask.permissions import Halt, Policy, Site, find_restriction, require_control
from rtask.solver import ClaudeSolver

SITE = Site("https://a.com", "b")


def load(tmp_path, body):
    f = tmp_path / "s.yaml"
    f.write_text(body, encoding="utf-8")
    return Policy.load(f)


def test_policy_is_exact_and_default_deny(tmp_path):
    p = load(tmp_path, "sites: [{origin: 'https://a.com', ai_permitted: true, basis: ok, path_prefixes: [/practice]}]")
    assert p.site_for("https://a.com/practice/1") and p.site_for("https://a.com:443/practice")
    for bad in ["https://a.com/practice-exam", "https://a.com/", "http://a.com/practice", "https://a.com.evil.io/practice",
                "https://a.com@evil.io/practice", "https://x.a.com/practice", "file:///practice", "about:blank"]:
        assert p.site_for(bad) is None, bad


def test_policy_needs_permission_basis_and_https(tmp_path):
    assert load(tmp_path, "sites: [{origin: 'https://a.com', basis: ok}]").sites == []
    with pytest.raises(ValueError, match="basis"):
        load(tmp_path, "sites: [{origin: 'https://a.com', ai_permitted: true}]")
    with pytest.raises(ValueError, match="https"):
        load(tmp_path, "sites: [{origin: 'http://a.com', ai_permitted: true, basis: ok}]")


@pytest.mark.parametrize("text", ["Do not use ChatGPT.", "Generative AI tools are prohibited", "Complete this without AI",
                                  "I agree to the Honor Code", "Requires LockDown Browser", "This quiz is graded",
                                  "Verify you are human", "timed assessment",
                                  "This quiz counts toward your final grade"])
def test_restrictions_found(text):
    assert find_restriction("https://a.com/x", "", "", text)


@pytest.mark.parametrize("text", ["What does AI stand for?", "Sam scored 80 on the final exam. What was his average?",
                                  "Which integrity check does TCP use?", "The doctor examined the patient."])
def test_ordinary_questions_pass(text):
    assert find_restriction("https://a.com/practice/1", "Practice", "Question 1", text) is None


def test_controls():
    for ok, role in [("Submit answer", "button"), ("Next", "button"), ("Finish", "radio"), ("Delete the file", "radio")]:
        require_control(SITE, ok, role, False)
    for bad in ["Submit", "Finish attempt", "Submit all answers", "Delete", "Accept all cookies"]:
        with pytest.raises(Halt):
            require_control(SITE, bad, "button", False)
    with pytest.raises(Halt):
        require_control(SITE, "Terminer", "button", True)


def obs():
    return Observation("https://a.com/", "T", "text", SITE, [Element(1, None, "radio", "Yes", checked=False)], b"png", "s", False)


def solver(*replies):
    sent, queue = [], list(replies)

    def handle(req):
        sent.append((req, json.loads(req.content)))
        return httpx2.Response(200, json=queue.pop(0))
    client = anthropic.Anthropic(api_key="test", http_client=anthropic.DefaultHttpxClient(
        transport=httpx2.MockTransport(handle)))
    return ClaudeSolver(client), sent


def message(content, stop="end_turn", **kw):
    return {"id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "content": content,
            "stop_reason": stop, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}, **kw}


DECISION = dict(status="question", question="q", reasoning="r", answer="Yes", confidence=0.9, needs_search=False,
                restriction_notice=None,
                actions=[dict(kind="click", element=1, value=None, is_final_submission=False)])


def test_decide_request_and_parse():
    s, sent = solver(message([{"type": "text", "text": json.dumps(DECISION)}]))
    d = s.decide(obs(), ["1. earlier"], None)
    assert d.actions[0].element == 1
    req, body = sent[0]
    assert body["output_config"]["effort"] == "high" and body["output_config"]["format"]["type"] == "json_schema"
    assert body["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in req.headers["anthropic-beta"]
    assert not {"temperature", "tool_choice", "thinking"} & set(body)
    assert [c["type"] for c in body["messages"][0]["content"]] == ["image", "text", "text"]


def test_refusal_halts():
    s, _ = solver(message([], "refusal", stop_details={"type": "refusal", "category": None, "explanation": None}))
    with pytest.raises(Halt, match="declined"):
        s.decide(obs(), [], None)


def test_truncated_reply_halts():
    s, _ = solver(message([{"type": "text", "text": '{"status": "ques'}], "max_tokens"))
    with pytest.raises(Halt, match="incomplete"):
        s.decide(obs(), [], None)


def test_missing_sign_in_is_explained(monkeypatch, tmp_path):
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path))
    with pytest.raises(Halt, match="not signed in"):
        ClaudeSolver().check_access()


def test_rejected_key_is_explained():
    client = anthropic.Anthropic(api_key="bad", http_client=anthropic.DefaultHttpxClient(
        transport=httpx2.MockTransport(lambda r: httpx2.Response(401, json={
            "type": "error", "error": {"type": "authentication_error", "message": "invalid"}}))))
    with pytest.raises(Halt, match="not signed in"):
        ClaudeSolver(client).check_access()


def test_research_resumes_and_survives_search_errors():
    use = {"type": "server_tool_use", "id": "t1", "name": "web_search", "input": {"query": "q"}}
    err = {"type": "web_search_tool_result", "tool_use_id": "t1",
           "content": {"type": "web_search_tool_result_error", "error_code": "unavailable"}}
    hit = {"type": "web_search_tool_result", "tool_use_id": "t1", "content": [
        {"type": "web_search_result", "url": "https://s.org", "title": "S", "encrypted_content": "x", "page_age": None}]}
    s, sent = solver(message([use, err], "pause_turn", container={"id": "c1", "expires_at": "2030-01-01T00:00:00Z", "skills": None}),
                     message([hit, {"type": "text", "text": "found", "citations": None}]))
    r = s.research(obs(), "q")
    assert r.notes == "found" and r.sources == [{"url": "https://s.org", "title": "S"}]
    assert sent[1][1]["container"] == "c1" and len(sent[1][1]["messages"]) == 2
