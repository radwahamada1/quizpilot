<p align="center">
  <img src="docs/media/logo.png" width="88" alt="Quizpilot logo">
</p>

<h1 align="center">Quizpilot</h1>

<p align="center">
  <b>A Chrome side panel that works through practice quizzes on the page you are looking at.</b><br>
  It reads the screen, picks each answer, clicks it, checks that the click took, and moves on. Every answer comes with its reason.
</p>

<p align="center">
  <a href="#install-in-two-minutes"><img alt="Install" src="https://img.shields.io/badge/install-2_minutes-e8553d"></a>
  <img alt="Chrome" src="https://img.shields.io/badge/Chrome-123%2B-4285F4">
  <img alt="Gemini" src="https://img.shields.io/badge/AI-Google_Gemini-8E75B2">
  <img alt="Cost" src="https://img.shields.io/badge/cost-free_key-2ea44f">
  <img alt="Languages" src="https://img.shields.io/badge/interface-English_%7C_%D8%A7%D9%84%D8%B9%D8%B1%D8%A8%D9%8A%D8%A9-555">
</p>

<p align="center">
  <img src="docs/media/promo.webp" width="100%" alt="Quizpilot demo: the logo, the one-paste setup, a real run answering six questions, and what it handles">
  <br><sub>The demo plays here without sound. <a href="https://github.com/radwahamada1/quizpilot/raw/main/promo/quizpilot-promo.mp4">Download the version with sound</a> (MP4, 52 seconds).</sub>
</p>

---

## What it does

| | |
|---|---|
| **Answers and explains** | Each answer gets a card: the question, the answer, how sure it is and why. Sources are listed when it searched the web. |
| **Checks its own clicks** | After every click it reads the page again to confirm the choice registered. If nothing changed, it says so on the card. |
| **Handles long pages** | Quizzes with every question on one page: it scrolls down and back up, and won't press Submit while a question is still blank. |
| **Works with custom controls** | Google Forms style circles, Microsoft Forms hidden inputs and star ratings, pop-up dropdowns, Moodle pages with a timer. |
| **Stays in its lane** | It stops on any exam, proctoring or "no AI" notice, in English or Arabic, and never presses pay, delete, sign-out, Clear form or Reset. |
| **Keeps a record** | Copy the summary or save it as a text file. The last run is still there when you reopen the panel. |
| **Speaks two languages** | English and Arabic, with a right-to-left layout. Answers come back in the language you choose. |

## Install in two minutes

Quizpilot isn't in the Chrome Web Store yet, so you load it yourself. You only do this once.

**1. Download it**

Go to the [latest release](https://github.com/radwahamada1/quizpilot/releases/latest), download `quizpilot-extension.zip` and unzip it. You get a folder with `manifest.json` inside.

<details>
<summary>Or clone the repository instead</summary>

```powershell
git clone https://github.com/radwahamada1/quizpilot.git
```

Use the `extension/dist` folder in the next step. It is already built.
</details>

**2. Load it into Chrome**

1. Open `chrome://extensions`.
2. Turn on **Developer mode**, top right.
3. Click **Load unpacked** and choose the unzipped folder (the one that contains `manifest.json`).
4. Click the puzzle-piece icon in the toolbar and pin **Quizpilot**.

<details>
<summary>"Manifest file is missing or unreadable"?</summary>

You picked a folder one level too high or too low. Choose the folder that has `manifest.json` directly inside it. When cloning, that is `extension/dist`, not `extension` and not `extension/node_modules`.
</details>

**3. Add your free Gemini key**

Click the Quizpilot button. The first time, the panel shows three steps:

<table>
<tr>
<td width="60%">

1. Press **Get your free key**. Google AI Studio opens in a new tab. Sign in with any Google account.
2. Press **Create API key**, then **Copy**.
3. Come back and paste it into the panel.

That's it: pasting checks the key with Google and saves it by itself. There is no Save button to press.

The key is free. Google never charges a free key; it only limits how many requests you can make per minute and per day.

</td>
<td><img src="docs/media/setup.png" width="300" alt="The setup screen with three numbered steps"></td>
</tr>
</table>

## Use it

1. Open a practice quiz in Chrome.
2. Click the **Quizpilot** button. The side panel opens.
3. Press **This is practice and AI help is allowed. Start**.
4. Keep the quiz tab in front while it works. It pauses if you switch tabs and carries on when you come back.

<p align="center">
  <img src="docs/media/demo.gif" width="860" alt="Quizpilot answering a ten-question quiz on one long page, with a card for each answer in the side panel">
  <br><sub>A real run with real Gemini: all ten questions on one long page, answered correctly in about 15 seconds.</sub>
</p>

Before the final Submit it asks you first, unless you tick **Press the final Submit without asking me**. Press **Stop** at any time; your answers stay on the page.

<table>
<tr>
<td align="center"><img src="docs/media/panel-en.png" width="300" alt="The panel after a run, in English"><br><sub>After a run</sub></td>
<td align="center"><img src="docs/media/panel-ar.png" width="300" alt="The panel after a run, in Arabic"><br><sub>The same panel in Arabic</sub></td>
</tr>
</table>

<details>
<summary><b>Settings</b></summary>

Open **Settings** at the top of the panel to:

- see which key is saved (only its last four characters are shown), change it or remove it;
- turn **Search the web when unsure** on or off. It is on by default. Free keys include a number of searches each month and are never charged;
- switch the language between English, Arabic, or Chrome's own language.
</details>

<details>
<summary><b>What the status line means</b></summary>

| Status | What is happening |
|---|---|
| `Working on question 3... · 6s` | Waiting for Gemini. A screen usually takes 4 to 8 seconds. |
| `Checking question 3 more carefully...` | The first answer wasn't sure, so it asks again with more thinking. |
| `Searching the web for question 3...` | Looking the answer up. Turn this off in Settings to skip it. |
| `Google is busy. Trying again in 2s...` | Google's per-minute limit or a busy server. It waits and retries, then switches to another model if needed. |
| `Paused: go back to the quiz tab so I can see it.` | It needs the quiz visible to take a screenshot. |
</details>

<details>
<summary><b>Troubleshooting</b></summary>

| You see | Do this |
|---|---|
| The Quizpilot button is missing | Pin it from the puzzle-piece menu. |
| `Can't reach Google` | Check your connection. A VPN or school network may block `generativelanguage.googleapis.com`. |
| `Google refused this key` | Make a new key in Google AI Studio and paste it under Settings, Change key. |
| `Google's Gemini isn't available in your country yet` | Google doesn't offer the free API in every region. |
| `You've used Google's free allowance for now` | Wait a minute. If it keeps appearing, the daily limit is used up until tomorrow, or use a key from another Google account. |
| `This page shows an assessment restriction` | Working as intended: it doesn't help on graded or proctored tests. |
| A click "had no visible effect" | Some sites only react to a physical mouse. Answer that question yourself and press Start again. |
</details>

## How it works

```mermaid
flowchart LR
    A[Read the page<br>text, controls, screenshot] --> B{Exam or<br>no-AI notice?}
    B -- yes --> X[Stop]
    B -- no --> C[Ask Gemini<br>which controls to use]
    C -- unsure --> D[Search the web<br>and think again]
    D --> E
    C -- sure --> E[Click, type or select]
    E --> F[Read again:<br>did it take?]
    F --> G{Final Submit?}
    G -- questions still blank --> A
    G -- no --> A
    G -- yes --> H[Ask you, then submit]
```

Each step sends one screenshot of the visible part of the page, the page text and a numbered list of its buttons and fields to Gemini. Gemini can only choose from that list, so it can't click anything that isn't there. The safety checks run in the extension itself, before and after Gemini's reply, so a page can't talk its way past them.

<details>
<summary><b>Speed and models</b></summary>

Measured on the ten-question page in the demo with a free key:

| Model | Time for the page | Correct |
|---|---|---|
| `gemini-3.5-flash-lite` (used first) | 6 s | 10 / 10 |
| `gemini-3.1-flash-lite` (first fallback) | 5.5 s | 10 / 10 |
| `gemini-3.5-flash` (last fallback) | 21 s | 10 / 10 |
| `gemini-flash-latest` (not used) | 26 to 43 s, often overloaded, 20 requests a day | 10 / 10 |

When a model's daily limit runs out or Google reports it overloaded, Quizpilot moves to the next one on the list.
</details>

<details>
<summary><b>Privacy</b></summary>

- Quizpilot only gets access to a tab when you click its button on that tab, and only for that site. It stops if the page leaves the site.
- Screenshots and page text of that tab go to Google's Gemini API under your own key. Nothing goes anywhere else; there is no Quizpilot server.
- Your key is stored in your Chrome profile, unencrypted. Remove it under Settings.
- Don't run it on pages showing personal information you wouldn't send to Google.
</details>

## Tested on

The patterns these platforms use, rebuilt as local copies in [`tests/platforms.py`](tests/platforms.py). Live sites can differ.

| Page | Real Gemini | Result |
|---|---|---|
| Ten questions on one long page | 15 s | 10 / 10 |
| Google Forms style: sections, custom circles, pop-up dropdown | 14 s | 4 / 4 |
| Microsoft Forms style: hidden inputs, stars, long page | 24 s | 5 / 5 |
| Moodle style: timer, three pages, confirm dialog | 21 s | 4 / 4 |

## Limits

- Drag-and-drop, audio, video and drawing on a canvas aren't supported.
- Quizzes embedded from a different site (an iframe from another domain) can't be read.
- Checking a click shows that it registered, not that the answer is right.
- The free key has per-minute and daily limits set by Google.
- It isn't in the Chrome Web Store, so Chrome needs Developer mode.

## For developers

<details>
<summary><b>Build and test the extension</b></summary>

```powershell
cd extension
npm install
node build.mjs            # builds extension/dist
node --test test/         # unit tests
```

Browser tests drive the real extension in Chrome with Playwright against a stand-in for the Gemini API:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m playwright install chrome
.venv\Scripts\python -m pytest tests
```

`docs/make_media.py` re-records the images in this README. It needs a real key in a `.gemini-key` file at the project root, which git ignores.

| Path | What it is |
|---|---|
| `extension/src/panel.*` | The side panel: setup, run, settings, summary |
| `extension/src/agent.js` | The loop: read, decide, act, verify |
| `extension/src/page.js` | Runs in the quiz page: finds controls, clicks, scrolls, picks from dropdowns |
| `extension/src/solver.js` | Talks to Gemini, with retries and model fallback |
| `extension/src/rules.js` | Exam and no-AI notice detection, buttons it never presses |
| `extension/src/i18n.js` | English and Arabic text |
| `tests/` | Practice quizzes, platform copies and browser tests |
</details>

<details>
<summary><b>Command-line version (Claude)</b></summary>

An older command-line version in `rtask/` opens its own Chrome window and uses the Claude API instead of Gemini. It only acts on sites listed in `sites.yaml`; listing a site is your statement that AI help is allowed there.

```powershell
.venv\Scripts\python -m rtask demo                          # practice quiz, leave it running
.venv\Scripts\python -m rtask run http://127.0.0.1:8765/    # in a second terminal
.venv\Scripts\python -m rtask login https://example.com/    # sign in yourself first, if a site needs it
```

Sign in with `ant auth login` or set `ANTHROPIC_API_KEY`; runs are billed to that account. Options for `run`: `--max-steps`, `--effort`, `--no-search`. Each run is saved in `runs/` with a screenshot per step and a `log.jsonl`.
</details>

## Use it fairly

Quizpilot is for practice quizzes, self-study and pages where AI help is allowed. Pressing Start is your statement that it is. It stops on exam and "no AI" notices it recognises, but it can miss one, so the call is yours.
