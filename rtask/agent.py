"""The loop: observe, decide, act, verify, repeat."""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

import anthropic
from playwright.sync_api import BrowserContext, Error as PWError, Page

from . import observe as ob
from .permissions import Halt, PermissionDenied, Policy, require_control
from .solver import Action, Decision, Solver


@dataclass
class Result:
    status: str  # complete | halted
    reason: str
    answered: list[dict] = field(default_factory=list)
    steps: int = 0


class Agent:
    def __init__(self, context: BrowserContext, policy: Policy, solver: Solver, log_dir: Path,
                 max_steps: int = 200, max_stalls: int = 3, search: bool = True,
                 search_below: float = 0.75, verify_timeout: float = 5.0, say=print):
        self.ctx, self.policy, self.solver = context, policy, solver
        self.max_steps, self.max_stalls = max_steps, max_stalls
        self.search, self.search_below = search, search_below
        self.verify_timeout, self.say = verify_timeout, say
        self.dir = Path(log_dir) / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        self.dir.mkdir(parents=True, exist_ok=True)
        self.history: list[str] = []
        self.page: Page | None = None
        self.blocked: str | None = None
        self.ctx.route("**/*", self._guard_navigation)
        self.ctx.on("page", self._on_page)

    # --- browser-level guards ---------------------------------------------
    def _guard_navigation(self, route) -> None:
        req = route.request
        if req.is_navigation_request():
            try:
                top = req.frame.parent_frame is None
            except PWError:  # a tab that is still opening has no frame yet
                top = True
            if top and req.url.startswith("http") and not self.policy.site_for(req.url):
                self.blocked = req.url
                route.abort("blockedbyclient")
                return
        route.fallback()

    def _on_page(self, page: Page) -> None:
        self.page = page  # follow new tabs; the gate checks them before anything is read

    def _raise_if_blocked(self) -> None:
        if self.blocked:
            raise PermissionDenied(f"blocked navigation to {self.blocked}, which is not a permitted site")

    # --- main loop --------------------------------------------------------
    def run(self, url: str) -> Result:
        res = Result("halted", "")
        try:
            site = self.policy.require_url(url)
            self._log("start", url=url, basis=site.basis)
            self.page = self.ctx.pages[0] if self.ctx.pages else self.ctx.new_page()
            self.page.goto(url, wait_until="domcontentloaded")
            res.reason = self._loop(res)
            res.status = "complete"
        except Halt as e:
            res.reason = str(e)
        except (anthropic.AuthenticationError, anthropic.CredentialsError):
            res.reason = "Claude API sign-in failed; see README.md"
        except anthropic.APIStatusError as e:
            res.reason = f"Claude API error {e.status_code}: {e.message}"
        except anthropic.APIConnectionError:
            res.reason = "could not reach the Claude API"
        except PWError as e:
            res.reason = (f"blocked navigation to {self.blocked}, which is not a permitted site"
                          if self.blocked else f"browser error: {e.message.splitlines()[0]}")
        finally:
            self._log("end", **asdict(res))
        return res

    def _loop(self, res: Result) -> str:
        stalls = 0
        while res.steps < self.max_steps:
            res.steps += 1
            obs = ob.observe(self.page, self.policy)
            shot = f"{res.steps:03d}.png"
            (self.dir / shot).write_bytes(obs.screenshot)

            d, sources = self._decide(obs)
            self._log("decision", step=res.steps, url=obs.url, screenshot=shot,
                      decision=d.model_dump(), sources=sources)
            if d.restriction_notice:
                raise PermissionDenied(f'page shows an assessment restriction: "{d.restriction_notice}"')
            if d.status == "complete":
                return d.reasoning
            if d.status == "blocked":
                raise Halt(f"stuck: {d.reasoning}")
            if d.status == "question":
                self.say(f"Q: {d.question}\nA: {d.answer}  (confidence {d.confidence:.0%})")

            ok, notes = self._perform(obs, d)
            self._log("actions", step=res.steps, verified=ok, notes=notes)
            self.history.append(
                f"{res.steps}. {d.question or 'navigation'} -> {d.answer or '-'}: " + "; ".join(notes))
            if ok and d.status == "question":
                res.answered.append({"question": d.question, "answer": d.answer,
                                     "confidence": d.confidence, "sources": sources})
            stalls = 0 if ok else stalls + 1
            if stalls >= self.max_stalls:
                raise Halt(f"{stalls} attempts in a row had no verified effect; last: {notes[-1]}")
        raise Halt(f"reached the limit of {self.max_steps} steps")

    def _decide(self, obs: ob.Observation) -> tuple[Decision, list[dict]]:
        d = self.solver.decide(obs, self.history, None)
        unsure = d.status == "question" and (d.needs_search or d.confidence < self.search_below)
        if not (self.search and unsure) or d.restriction_notice:
            return d, []
        self.say(f"Searching: {d.question}")
        found = self.solver.research(obs, d.question)
        return self.solver.decide(obs, self.history, found), found.sources

    # --- acting and verifying ---------------------------------------------
    def _perform(self, obs: ob.Observation, d: Decision) -> tuple[bool, list[str]]:
        if not d.actions:
            return False, ["no action was chosen"]
        notes = []
        for i, a in enumerate(d.actions):
            before = self.page, self.page.url
            ok, note = self._act(obs, a)
            notes.append(note)
            if not ok:
                return False, notes
            if (self.page, self.page.url) != before and i + 1 < len(d.actions):
                notes.append("page changed; remaining actions dropped")
                break
        return True, notes

    def _act(self, obs: ob.Observation, a: Action) -> tuple[bool, str]:
        page = self.page
        ob.check_page(page, self.policy)  # the page may have changed while the model was thinking
        if a.kind == "scroll":
            moved = page.evaluate(
                "() => { const y = scrollY; scrollBy({top: innerHeight * 0.85, behavior: 'instant'}); return scrollY > y }")
            return moved, "scrolled down" if moved else "could not scroll further"

        el = obs.element(a.element)
        if el is None:
            return False, f"control {a.element} does not exist on this screen"
        name = el.label or f"control {el.id}"
        try:
            now = ob.describe(el.handle)
            attached = el.handle.evaluate("e => e.isConnected")
        except PWError:
            return False, f'"{name}" is gone from the page'
        if not attached or (now["role"], now["label"]) != (el.role, el.label):
            return False, f'"{name}" changed since it was read'
        require_control(obs.site, name, el.role, a.is_final_submission)
        if now["href"].startswith("http"):
            self.policy.require_url(now["href"])

        self.blocked = None
        before = ob.snapshot(page, self.policy)[4]
        want = None  # what the control itself should look like afterwards
        try:
            if a.kind == "select":
                if el.role != "select" or a.value not in el.options:
                    return False, f'"{a.value}" is not an option of "{name}"'
                el.handle.select_option(label=a.value)
                want = lambda s: s["value"] == a.value
            elif a.kind == "type":
                if el.role != "text" or a.value is None:
                    return False, f'"{name}" does not take text'
                el.handle.fill(a.value, timeout=5000)
                want = lambda s: s["value"].split() == a.value.split()
            elif el.role in ("radio", "checkbox", "option") and now["checked"] is not None:
                target = a.kind == "click"
                if now["checked"] == target:
                    return True, f'"{name}" was already {"selected" if target else "cleared"}'
                el.handle.click(timeout=5000)
                want = lambda s: s["checked"] == target
            elif a.kind == "click":
                el.handle.click(timeout=5000)
            else:
                return False, f'"{name}" can\'t be unchecked'
        except PWError as e:
            self._raise_if_blocked()
            return False, f'could not use "{name}": {e.message.splitlines()[0]}'
        return self._verify(page, obs.url, el, name, before, want)

    def _verify(self, page: Page, url: str, el: ob.Element, name: str, before: str, want) -> tuple[bool, str]:
        end = time.monotonic() + self.verify_timeout
        while True:
            self._raise_if_blocked()
            if self.page is not page:
                self._check_new_tab()
                return True, f'"{name}" opened a new tab'
            if page.url != url:
                return True, f'"{name}" moved to another page'
            try:
                if want:
                    if want(ob.describe(el.handle)):
                        return True, f'"{name}" verified'
                elif ob.snapshot(page, self.policy)[4] != before:
                    return True, f'"{name}" changed the page'
            except PWError:
                pass  # navigating; read again
            if time.monotonic() > end:
                return False, f'"{name}" had no visible effect'
            page.wait_for_timeout(100)

    def _check_new_tab(self) -> None:
        try:
            self.page.wait_for_url(lambda u: u != "about:blank", timeout=10000, wait_until="commit")
        except PWError:
            pass
        self._raise_if_blocked()
        self.policy.require_url(self.page.url)

    def _log(self, event: str, **data) -> None:
        line = {"time": datetime.now().isoformat(timespec="seconds"), "event": event, **data}
        with (self.dir / "log.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
