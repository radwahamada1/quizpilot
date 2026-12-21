from __future__ import annotations

import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

from .agent import Agent
from .permissions import Halt, Policy

ROOT = Path(__file__).resolve().parent.parent


def open_browser(p, channel: str, profile: Path, headless: bool = False):
    return p.chromium.launch_persistent_context(
        str(profile), channel=channel, headless=headless, viewport={"width": 1280, "height": 900})


def main() -> int:
    ap = argparse.ArgumentParser(prog="rtask", description="Solves on-screen tasks on sites you have permitted.")
    ap.add_argument("--sites", default=str(ROOT / "sites.yaml"))
    ap.add_argument("--browser", choices=["chrome", "msedge"], default="chrome")
    sub = ap.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="work through the tasks at a URL")
    run.add_argument("url")
    run.add_argument("--max-steps", type=int, default=200)
    run.add_argument("--effort", choices=["low", "medium", "high", "xhigh", "max"], default="high")
    run.add_argument("--no-search", action="store_true")
    login = sub.add_parser("login", help="open the agent's browser so you can sign in yourself")
    login.add_argument("url")
    sub.add_parser("demo", help="serve the practice quiz on http://127.0.0.1:8765")
    a = ap.parse_args()

    if a.cmd == "demo":
        from .demo import serve
        server = serve(8765)
        print("Practice quiz: http://127.0.0.1:8765/  (Ctrl+C to stop)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0

    try:
        policy = Policy.load(a.sites)
        policy.require_url(a.url)
        if a.cmd == "run":
            from .solver import ClaudeSolver
            solver = ClaudeSolver(effort=a.effort)
            solver.check_access()
    except (Halt, ValueError, OSError) as e:
        print(f"refused: {e}")
        return 2
    with sync_playwright() as p:
        ctx = open_browser(p, a.browser, ROOT / ".profile")
        if a.cmd == "login":
            (ctx.pages[0] if ctx.pages else ctx.new_page()).goto(a.url)
            input("Sign in, then press Enter here. The agent is not running. ")
            ctx.close()
            return 0
        agent = Agent(ctx, policy, solver, ROOT / "runs",
                      max_steps=a.max_steps, search=not a.no_search)
        r = agent.run(a.url)
        ctx.close()
    print(f"\n{r.status}: {r.reason}\n{len(r.answered)} answered in {r.steps} steps. Log: {agent.dir}")
    return 0 if r.status == "complete" else 1


if __name__ == "__main__":
    sys.exit(main())
