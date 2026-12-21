"""First-run key setup, tried the way a beginner would, in a real Chrome with the built extension."""
import pytest
from playwright.sync_api import expect

from test_extension import api, ext, quiz, run, start, status  # noqa: F401  (fixtures)

GOOD = "AIzaSyA1234567890abcdefghijklmnopqrstuv"
BAD_KEY = (400, [{"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}}])


@pytest.fixture
def panel(ext, quiz, api):
    """The panel as it first opens on a fresh install: no key saved."""
    api.reset()
    tab = ext.new_page()
    tab.goto(quiz.url + "/")
    sw = ext.service_workers[0] if ext.service_workers else ext.wait_for_event("serviceworker")
    tab_id = sw.evaluate("async (u) => (await chrome.tabs.query({})).filter(t => t.url === u).at(-1).id", tab.url)
    with ext.expect_page() as info:
        sw.evaluate("(id) => chrome.windows.create({url: `panel.html?tab=${id}`, type: 'popup', width: 400, height: 800})", tab_id)
    p = info.value
    p.wait_for_load_state()
    p.evaluate("() => chrome.storage.local.clear()")
    p.reload()
    p.wait_for_load_state()
    yield p
    for pg in (p, tab):
        if not pg.is_closed():
            pg.close()


def saved(panel):
    return panel.evaluate("() => chrome.storage.local.get(['apiKey', 'model'])")


def enter(panel, text):
    panel.fill("#key", text)
    panel.click("#check-key")


def test_fresh_install_opens_on_setup(panel):
    expect(panel.locator("#setup")).to_be_visible()
    expect(panel.locator("#start")).to_be_hidden()
    expect(panel.locator("#gear")).to_be_hidden()
    expect(panel.locator("#key")).to_be_focused()


def test_get_key_button_opens_google_ai_studio(panel, ext):
    with ext.expect_page() as info:
        panel.click("#get-key")
    assert info.value.url.startswith("https://aistudio.google.com/apikey") or "accounts.google.com" in info.value.url
    info.value.close()


def test_good_key_is_checked_saved_and_ready(panel, api):
    enter(panel, f'  "{GOOD}"\n')
    expect(panel.locator("#start")).to_be_visible()
    assert "press Start" in status(panel)
    assert saved(panel) == {"apiKey": GOOD, "model": "gemini-3.5-flash-lite"}
    headers, path = api.requests[-1]
    assert headers["x-goog-api-key"] == GOOD and path.startswith("/v1beta/models")
    panel.click("#gear")
    expect(panel.locator("#key-state")).to_contain_text("…stuv")
    assert GOOD not in panel.content()  # the full key is never shown again


def test_pasting_checks_by_itself(panel):
    panel.focus("#key")
    panel.evaluate("""(k) => { const i = document.getElementById('key'); i.value = k;
        i.dispatchEvent(new ClipboardEvent('paste', {bubbles: true})); }""", f"GEMINI_API_KEY={GOOD}")
    expect(panel.locator("#start")).to_be_visible()
    assert saved(panel)["apiKey"] == GOOD


def test_falls_back_when_the_first_model_is_not_offered(panel, api):
    api.models = ["gemini-3.1-flash-lite", "gemini-3.8-flash"]
    enter(panel, GOOD)
    expect(panel.locator("#start")).to_be_visible()
    assert saved(panel)["model"] == "gemini-3.1-flash-lite"


@pytest.mark.parametrize("text,words", [
    ("", "Paste your key"),
    ("sk-ant-api03-abcdef", "Claude key"),
    ("sk-proj-abcdef", "OpenAI"),
    ("AIzaSyA12345", "cut off"),
])
def test_wrong_pastes_are_explained_without_asking_google(panel, api, text, words):
    enter(panel, text)
    expect(panel.locator("#key-msg")).to_contain_text(words)
    assert api.requests == [] and saved(panel) == {}
    expect(panel.locator("#start")).to_be_hidden()


@pytest.mark.parametrize("reply,words", [
    (BAD_KEY, "didn't accept this key"),
    ((403, {"error": {"code": 403, "message": "Generative Language API has not been used in project 1 before or it is disabled.",
                      "status": "PERMISSION_DENIED"}}), "make a new key"),
    ((400, {"error": {"code": 400, "message": "User location is not supported for the API use.", "status": "FAILED_PRECONDITION"}}),
     "isn't available in your country"),
    ((429, {"error": {"code": 429, "message": "Resource has been exhausted.", "status": "RESOURCE_EXHAUSTED"}}), "free allowance"),
    ((500, {"error": {"code": 500, "message": "Internal error.", "status": "INTERNAL"}}), "having trouble"),
    ("drop", "internet connection"),
    ("slow", "took too long"),
])
def test_google_problems_are_explained_and_nothing_is_saved(panel, api, reply, words):
    api.check_reply = reply
    enter(panel, GOOD)
    expect(panel.locator("#key-msg")).to_contain_text(words, timeout=20000)
    assert saved(panel) == {}
    expect(panel.locator("#check-key")).to_be_enabled()
    api.check_reply = None  # fixing it and trying again works
    panel.click("#check-key")
    expect(panel.locator("#start")).to_be_visible()


def test_typing_again_clears_the_old_message(panel):
    enter(panel, "sk-ant-x")
    expect(panel.locator("#key-msg")).not_to_be_empty()
    panel.type("#key", "y")
    expect(panel.locator("#key-msg")).to_be_empty()


def test_remove_and_change_key(panel):
    enter(panel, GOOD)
    expect(panel.locator("#start")).to_be_visible()
    panel.click("#gear")
    panel.click("#change-key")
    expect(panel.locator("#setup")).to_be_visible()
    panel.click("#cancel-setup")  # changing your mind keeps the old key
    expect(panel.locator("#start")).to_be_visible()
    assert saved(panel)["apiKey"] == GOOD
    panel.click("#gear")
    panel.click("#remove-key")
    expect(panel.locator("#setup")).to_be_visible()
    expect(panel.locator("#cancel-setup")).to_be_hidden()
    assert saved(panel) == {}


def test_key_turned_off_mid_run_sends_you_back_to_setup(run, api):
    api.post_reply = lambda body: (403, [{"error": {"code": 403, "message": "Your API key was reported as leaked. Please use another API key.",
                                                    "status": "PERMISSION_DENIED"}}])
    _, panel = run(wait=False)
    expect(panel.locator("#setup")).to_be_visible(timeout=30000)
    expect(panel.locator("#key-msg")).to_contain_text("turned this key off")
    expect(panel.locator("#cancel-setup")).to_be_visible()


def test_daily_limit_mid_run_keeps_the_key(run, api):
    api.post_reply = lambda body: (429, {"error": {"code": 429, "message": "Quota exceeded for metric requests per day.",
                                                   "status": "RESOURCE_EXHAUSTED"}})
    _, panel = run()
    assert "free allowance" in status(panel)
    expect(panel.locator("#setup")).to_be_hidden()
    assert panel.evaluate("() => chrome.storage.local.get('apiKey')")["apiKey"] == "test-key"


def test_model_not_offered_mid_run_switches_and_finishes(run, api):
    api.post_reply = lambda body: (404, {"error": {"code": 404, "message": "models/gemini-3.5-flash-lite is not found",
                                                   "status": "NOT_FOUND"}}) if body["model"] == "gemini-3.5-flash-lite" else None
    _, panel = run()
    assert status(panel) == "Done. You scored 6 out of 6."
    assert panel.evaluate("() => chrome.storage.local.get('model')")["model"] == "gemini-3.1-flash-lite"


def test_google_never_answering_gives_a_clear_message(run, api):
    api.post_reply = lambda body: "slow"
    _, panel = run("/q/1")
    assert "took too long" in status(panel)
