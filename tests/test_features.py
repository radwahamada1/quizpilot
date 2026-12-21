"""Run summary, the web-search switch and the Arabic interface, in a real Chrome with the built extension."""
import re

import pytest
from playwright.sync_api import expect

from test_extension import api, ext, quiz, run, start, status  # noqa: F401  (fixtures)


def store(ext, **values):
    sw = ext.service_workers[0] if ext.service_workers else ext.wait_for_event("serviceworker")
    sw.evaluate("(v) => chrome.storage.local.set(v)", values)


@pytest.fixture(autouse=True)
def plain_settings(ext):
    store(ext, lang="en", search=True)
    yield
    store(ext, lang="en", search=True)


def test_summary_can_be_copied_saved_and_survives_closing(run, ext):
    tab, panel = run()
    expect(panel.locator("#summary")).to_be_visible()
    expect(panel.locator("#summary-label")).to_contain_text("Last run")

    panel.evaluate("() => { window.copied = null; navigator.clipboard.writeText = async (s) => { window.copied = s; }; }")
    panel.click("#copy")
    expect(panel.locator("#summary-msg")).to_have_text("Copied.")
    text = panel.evaluate("() => window.copied")
    assert "Result: Done. You scored 6 out of 6." in text and text.count("   Answer: ") == 6
    assert "https://example.org/s" in text  # the chart question's source

    with panel.expect_download() as dl:
        panel.click("#save-summary")
    assert re.fullmatch(r"quizpilot-\d{4}-\d\d-\d\d-\d\d-\d\d\.txt", dl.value.suggested_filename)
    saved = open(dl.value.path(), encoding="utf-8-sig").read()
    assert saved == text

    url = panel.url  # reopening the panel shows the last run again
    panel.close()
    again = ext.new_page()
    again.goto(url)
    expect(again.locator("article")).to_have_count(6)
    expect(again.locator("#summary")).to_be_visible()
    assert again.inner_text("#status") == "Done. You scored 6 out of 6."
    again.close()


def test_searches_can_be_turned_off(run, api, ext):
    store(ext, search=False)
    _, panel = run()
    assert status(panel) == "Done. You scored 6 out of 6."
    assert not any(isinstance(b, dict) and "tools" in b for _, b in api.requests)
    panel.click("#gear")
    expect(panel.locator("#search")).not_to_be_checked()


def test_search_setting_is_on_by_default_and_used(run, api):
    _, panel = run()
    assert any(isinstance(b, dict) and "tools" in b for _, b in api.requests)


def test_arabic_interface(run, api, ext):
    store(ext, lang="ar")
    _, panel = run()
    assert panel.evaluate("() => [document.documentElement.dir, document.documentElement.lang]") == ["rtl", "ar"]
    assert panel.inner_text("#start").endswith("ابدأ")
    assert panel.inner_text("#count") == "تمت الإجابة عن 6"
    assert status(panel).startswith("انتهى.")
    body = next(b for _, b in api.requests if isinstance(b, dict) and "response_format" in b)
    assert "in Arabic" in body["system_instruction"]


def test_arabic_messages_when_it_stops(run, ext):
    store(ext, lang="ar")
    _, panel = run("/exam")
    assert "لن أجيب عنها" in status(panel)


def test_language_can_be_switched_in_settings(run, ext):
    _, panel = run("/q/6", wait=False)
    panel.wait_for_selector("#start:visible", timeout=90000)
    panel.click("#gear")
    panel.select_option("#lang", "ar")
    expect(panel.locator("#gear")).to_have_text("الإعدادات")
    assert panel.evaluate("() => document.documentElement.dir") == "rtl"
    panel.select_option("#lang", "en")
    expect(panel.locator("#gear")).to_have_text("Settings")


def test_arabic_setup_screen(ext, quiz):
    store(ext, lang="ar", apiKey=None)
    sw = ext.service_workers[0]
    sw.evaluate("() => chrome.storage.local.remove(['apiKey', 'model'])")
    page = ext.new_page()
    page.goto(f"chrome-extension://{ext.ext_id}/panel.html?tab=1")
    expect(page.locator("#setup")).to_be_visible()
    expect(page.locator("#get-key")).to_have_text("احصل على مفتاحك المجاني")
    page.fill("#key", "sk-ant-api03-x")
    page.click("#check-key")
    expect(page.locator("#key-msg")).to_contain_text("مفتاح Claude")
    page.close()
