"""Run the reference agent on a real browser.

    pip install playwright && playwright install chromium
    export LLM_BASE_URL=http://localhost:11434/v1 LLM_MODEL=<a model you have pulled>
    python3 examples/run_agent.py "Find the latest release version of Playwright on its GitHub releases page" \
        --start https://github.com/microsoft/playwright/releases --allow github.com

Risky clicks (buy, submit, delete, ...) ask for confirmation in the terminal.
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from mini_browser_agent import Agent, Policy  # noqa: E402
from mini_browser_agent.llm import make_llm  # noqa: E402
from mini_browser_agent.playwright_browser import PlaywrightBrowser  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("task")
    p.add_argument("--start", default="about:blank")
    p.add_argument("--allow", action="append", default=[], help="allowed domain (repeatable)")
    p.add_argument("--headed", action="store_true")
    p.add_argument("--max-steps", type=int, default=20)
    a = p.parse_args()

    browser = PlaywrightBrowser(headless=not a.headed, start_url=a.start)
    agent = Agent(
        task=a.task,
        browser=browser,
        llm=make_llm(),
        policy=Policy(allowed_domains=set(a.allow)),
        confirm=lambda q: input(f"Allow? {q} [y/N] ").strip().lower() == "y",
        ask_human=lambda q: input(f"Agent asks: {q}\n> ").strip(),
        max_steps=a.max_steps,
    )
    try:
        answer = agent.run()
    finally:
        browser.close()
    for s in agent.history:
        print(f"{s.n:2d}. {s.action} -> {s.result}")
    print("\nANSWER:", answer)


if __name__ == "__main__":
    main()
