"""mini_browser_agent: a small, readable reference browser agent.

The loop, page observation, action parsing and safety policy are pure Python
(standard library). A Playwright adapter is provided for real browsers.
"""

from .dom import Element, Observation, observe_html
from .actions import Action, ActionError, parse_action, ACTION_SPECS
from .policy import Policy, PolicyDecision, looks_like_injection
from .agent import Agent, Step, BrowserLike

__all__ = [
    "Element", "Observation", "observe_html",
    "Action", "ActionError", "parse_action", "ACTION_SPECS",
    "Policy", "PolicyDecision", "looks_like_injection",
    "Agent", "Step", "BrowserLike",
]
