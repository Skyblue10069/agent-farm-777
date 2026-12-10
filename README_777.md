# Agent Farm 777

777 autonomous agents working 24/7. Hierarchical AI. Collective brain. All earnings → MTN MoMo.

---

## Hierarchy

```
1   Director      — strategic decisions, sets goals for all 7 teams
7   Team Leads    — each manages ~110 agents, breaks goals into tasks
70  Specialists   — real work: Gumroad, freelance, bounties, content, microtasks
699 Workers       — bulk batch execution (text tasks, no browser)
```

## What agents do

| Specialist Type | What they do |
|----------------|--------------|
| `writer` ✍️ | Gumroad products, Dev.to articles, Medium posts |
| `coder` 💻 | OSS bounties (IssueHunt/Algora), code products |
| `marketer` 📢 | Fiverr gigs, PeoplePerHour proposals |
| `researcher` 🔍 | Scout new platforms, feed brain with discoveries |
| `publisher` 📦 | List products on Gumroad, Ko-fi, marketplaces |
| `translator` 🌍 | French/English translation gigs |
| `outreacher` 📧 | Cold outreach, freelance applications |
| `analyst` 📊 | Opportunity scoring, pricing strategy |
| `support` 🤝 | Account management, platform compliance |
| `designer` 🎨 | Canva templates, visual product creation |

## How it runs (free)

GitHub Actions — free for public repos:
- Runs every 4 hours (6 cycles/day)
- Ubuntu runner with 7GB RAM
- Playwright Chromium (max 10 concurrent browsers)
- Local Ollama LLM as fallback (zero API calls)
- State persists via git commits

---

## Setup — 3 steps

### Step 1: Create GitHub repo
1. github.com → New repository → **public** (required for free Actions minutes)
2. Name: `agent-farm-777`
3. Upload ALL files from this zip

### Step 2: Add secrets
In your repo → Settings → Secrets and variables → Actions → New repository secret:

**Required (minimum to start):**
```
GROQ_API_KEY          → groq.com free account → API Keys
PAYOUT_MOBILE_MONEY_MSISDN → your MTN number e.g. 237650832850
```

**Add when ready for real payouts:**
```
MTN_CLIENT_ID
MTN_CLIENT_SECRET
MTN_SUBSCRIPTION_KEY
MTN_WITHDRAWALS_URL
```

**Add for more income channels:**
```
GUMROAD_ACCESS_TOKEN  → gumroad.com/settings/advanced
ISSUEHUNT_API_KEY     → issuehunt.io (OSS bounties)
MEDIUM_INTEGRATION_TOKEN
DEVTO_API_KEY
```

**Add variables (not secrets) in Settings → Variables:**
```
MTN_LIVE_PAYOUT_ENABLED = true   (when ready)
MTN_TARGET_ENVIRONMENT  = mtncameroon
```

### Step 3: Enable Actions + Pages
1. Repo → Actions tab → Enable workflows
2. Repo → Settings → Pages → Source: main branch / root
   - Your marketplace will be live at `https://yourusername.github.io/agent-farm-777/`
3. Go to Actions → "Agent Farm 777" → Run workflow (manual trigger)

---

## LLM budget (Groq free tier)

Groq gives 14,400 requests/day. Per cycle:
```
Director:   10 calls
Team Leads: 49 calls  (7 × 7)
Specialists: 350 calls (70 × 5)
Workers:    ~200 calls (699 batched 4-at-a-time)
Total:      ~609 calls/cycle × 6 cycles = ~3,654/day ✅
```
Stays well under the free limit.

If Groq quota runs out, falls back to:
- Google Gemini (free)
- OpenRouter free models
- Hugging Face (free)
- Local Ollama on the GitHub runner (zero calls)

---

## File structure

```
init_777.py              ← spawns all 777 agents into state.json
orchestrator_777.py      ← main cycle runner (director → leads → specs → workers)
agent_scaffold.py        ← role assignment + hierarchy logic
collective_brain.py      ← shared AI brain, generational scaffold
free_llm.py              ← Groq / Gemini / OpenRouter / HF
local_llm.py             ← Ollama local (GitHub runner, zero cost)
browser_controller.py    ← Playwright browser for specialists
app_installer.py         ← web app signups + ADB Android
account_factory.py       ← creates platform accounts
email_system.py          ← temp + persistent email for signups
captcha_handler.py       ← hCaptcha accessibility bypass
agent_comms.py           ← agents talk to each other (file bus)
digital_product_factory.py ← writes + lists Gumroad products
real_earning_platforms.py  ← Gumroad API, MTurk, IssueHunt, Ko-fi
bounty_hunter.py         ← finds + drafts OSS bounty solutions
llm_work_executor.py     ← executes text work (articles, proposals, code)
extra_income.py          ← ySense, Picoworkers, CoinPayU, RapidWorkers
web_access.py            ← Playwright web browsing + SearXNG fallback
payout_mtn.py            ← MTN MoMo transfers
payout_consolidator.py   ← sweeps all earnings → your number
dashboard_generator.py   ← builds dashboard.html
marketplace_generator.py ← builds index.html (GitHub Pages marketplace)
containment_watchdog.py  ← safety watchdog
.github/workflows/
  survival_777.yml       ← GitHub Actions, runs every 4 hours
state.json               ← all 777 agents (auto-created)
```
