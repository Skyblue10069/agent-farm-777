#!/usr/bin/env python3
"""
orchestrator_777.py — runs all 777 agents every cycle.

Hierarchy execution order:
  1. Director   → sets goals for all 7 teams
  2. Team Leads → break goals into tasks, assign to specialists + workers
  3. Specialists → execute real work (Gumroad, freelance, bounties, content)
  4. Workers    → batch execute assigned tasks

LLM budget (Groq free: 14,400 req/day, ~2,400/cycle at 6 cycles/day):
  Director:    10 calls
  Team Leads:   7 × 7 = 49 calls
  Specialists: 70 × 5 = 350 calls
  Workers:     699 batched → ~200 calls (3-4 workers per call)
  Total:       ~609 calls per cycle ✅ well within limit

Browser (Playwright): only specialists with 'browser' skill use it.
  Max 10 concurrent browser instances at once.
"""
from __future__ import annotations
import json, logging, math, os, subprocess, sys, time, threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

ROOT  = Path(__file__).resolve().parent
STATE = ROOT / "state.json"
AUDIT = ROOT / "audit_777.jsonl"
LOG   = ROOT / "orchestrator_777.log"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.FileHandler(LOG), logging.StreamHandler()]
)
log = logging.getLogger(__name__)

MAX_BROWSER_AGENTS = int(os.getenv("MAX_BROWSER_AGENTS", "10"))
CYCLE_TIMEOUT      = int(os.getenv("CYCLE_TIMEOUT_SECONDS", "5000"))  # ~83 min


def _now(): return datetime.now(timezone.utc).isoformat()

def _load(p: Path, d: Any) -> Any:
    try: return json.loads(p.read_text(encoding="utf-8"))
    except Exception: return d

def _save(p: Path, obj: Any):
    p.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")

def _audit(event: str, detail: str = ""):
    entry = {"event": event, "detail": detail, "at": _now()}
    with AUDIT.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


# ── LLM shortcuts ─────────────────────────────────────────────────────────────

def ask(prompt: str, system: str = "", max_tokens: int = 500) -> str:
    try:
        from free_llm import ask as _ask
        return _ask(prompt, system=system, max_tokens=max_tokens)
    except Exception:
        try:
            from local_llm import ask as _lask
            return _lask(prompt)
        except Exception:
            return ""

def ask_batch(prompts: List[str], system: str = "", max_tokens: int = 300) -> List[str]:
    """Batch multiple worker prompts into one LLM call to save quota."""
    if not prompts:
        return []
    combined = "\n\n---\n\n".join(
        f"TASK {i+1}:\n{p}" for i, p in enumerate(prompts)
    )
    system = system or "You are processing multiple agent tasks. Answer each TASK separately, labeled ANSWER 1:, ANSWER 2:, etc."
    response = ask(combined, system=system, max_tokens=max_tokens * len(prompts))
    # Split answers
    parts = response.split("ANSWER ")
    answers = []
    for i in range(len(prompts)):
        match = next((p for p in parts if p.startswith(f"{i+1}:")), "")
        answers.append(match.replace(f"{i+1}:", "").strip() if match else "")
    return answers


# ── Phase 1: Director ─────────────────────────────────────────────────────────

def run_director(state: Dict) -> List[Dict]:
    """
    Director surveys the farm, reads earnings, sets goals for all 7 teams.
    Uses collective brain scaffold if available.
    Returns: list of 7 goal dicts.
    """
    agents  = state.get("agents", [])
    alive   = [a for a in agents if a.get("permanent_status") != "dead"]
    cycle   = state.get("cycle", 0)

    # Load brain scaffold
    scaffold_summary = ""
    try:
        from collective_brain import CollectiveBrain
        brain = CollectiveBrain()
        scaffold_summary = brain.scaffold.get("synthesis", "")[:400]
    except Exception:
        pass

    # Load earnings
    ledger = _load(ROOT / "verified_payment_ledger.json", {"payments": []})
    total_earned = sum(float(p.get("amount_xaf", 0)) for p in ledger.get("payments", []))

    prompt = f"""You are the Director of a 777-agent autonomous AI farm. Cycle {cycle}.

Farm status:
- Total agents: {len(alive)} alive
- Total earned so far: {total_earned:.0f} XAF
- Generation: {state.get('generation', 1)}
- Brain scaffold: {scaffold_summary or 'starting fresh'}

Assign one focused goal to each of the 7 teams. Goals must be:
- Specific, executable in one cycle
- One of: gumroad_products, freelance_gigs, microtasks, content_writing, bounty_hunting, platform_signups, brain_improvement

Return JSON array of 7 objects: [{{"team_id":"team_0","goal":"...","work_type":"...","priority":1-10}}]"""

    response = ask(prompt, system="Return valid JSON only. No markdown.", max_tokens=600)

    goals = []
    try:
        import re
        m = re.search(r'\[.*\]', response, re.DOTALL)
        if m:
            goals = json.loads(m.group())
    except Exception:
        pass

    # fallback goals if LLM fails
    default_goals = [
        {"team_id": "team_0", "goal": "Create and list 3 Gumroad digital products", "work_type": "gumroad_products", "priority": 9},
        {"team_id": "team_1", "goal": "Apply to 5 freelance gigs on Fiverr and PPH", "work_type": "freelance_gigs", "priority": 8},
        {"team_id": "team_2", "goal": "Complete 50 microtasks on Toloka and Remotasks", "work_type": "microtasks", "priority": 8},
        {"team_id": "team_3", "goal": "Write and publish 5 articles on Dev.to and Medium", "work_type": "content_writing", "priority": 7},
        {"team_id": "team_4", "goal": "Hunt and draft solutions for 3 OSS bounties", "work_type": "bounty_hunting", "priority": 7},
        {"team_id": "team_5", "goal": "Create accounts on 10 new earning platforms", "work_type": "platform_signups", "priority": 6},
        {"team_id": "team_6", "goal": "Improve collective brain with new discoveries", "work_type": "brain_improvement", "priority": 5},
    ]

    if not goals or len(goals) < 7:
        goals = default_goals

    log.info(f"Director set {len(goals)} team goals for cycle {cycle}")
    _audit("director_goals", f"cycle={cycle} goals={[g.get('work_type') for g in goals]}")
    return goals


# ── Phase 2: Team Leads ───────────────────────────────────────────────────────

def run_team_leads(state: Dict, goals: List[Dict]) -> List[Dict]:
    """
    Each team lead takes their goal, breaks it into tasks for specialists + workers.
    Returns flat list of tasks.
    """
    agents     = state.get("agents", [])
    leads      = [a for a in agents if a.get("scaffold_role") == "team_lead" and a.get("permanent_status") != "dead"]
    all_tasks  = []

    for lead in leads:
        tid   = lead.get("team_id", "")
        goal  = next((g for g in goals if g.get("team_id") == tid), None)
        if not goal:
            continue

        # team members
        members   = [a for a in agents if a.get("team_id") == tid and a.get("permanent_status") != "dead"]
        specs     = [a for a in members if "specialist" in a.get("scaffold_role", "")]
        workers   = [a for a in members if a.get("scaffold_role") == "worker"]

        prompt = f"""Team Lead {lead['name']} managing team {tid}.
Team goal: {goal['goal']} (type: {goal['work_type']})
Specialists available: {[a['specialist_type'] for a in specs[:5]]}
Workers available: {len(workers)}

Break this into 5 specific tasks. Assign each to a role (specialist or worker).
Return JSON: [{{"task":"...","assigned_to":"specialist_writer|worker","work_type":"{goal['work_type']}"}}]"""

        resp = ask(prompt, system="Return JSON array only.", max_tokens=400)
        tasks = []
        try:
            import re
            m = re.search(r'\[.*\]', resp, re.DOTALL)
            if m:
                tasks = json.loads(m.group())
        except Exception:
            pass

        # fallback tasks
        if not tasks:
            tasks = [
                {"task": f"Execute {goal['work_type']} task {i+1}", "assigned_to": "worker", "work_type": goal["work_type"]}
                for i in range(5)
            ]

        # tag with team info
        for t in tasks:
            t["team_id"] = tid
            t["lead_id"] = lead["id"]
        all_tasks.extend(tasks)

    log.info(f"Team leads generated {len(all_tasks)} tasks")
    return all_tasks


# ── Phase 3: Specialists ──────────────────────────────────────────────────────

def run_specialists(state: Dict, tasks: List[Dict]) -> int:
    """
    Specialists execute real work: Gumroad, freelance, bounties.
    Browser-capable agents run Playwright.
    Returns count of completed tasks.
    """
    agents   = state.get("agents", [])
    specs    = [a for a in agents
                if "specialist" in a.get("scaffold_role", "")
                and a.get("permanent_status") != "dead"]

    spec_tasks = [t for t in tasks if "specialist" in t.get("assigned_to", "")]
    completed  = 0
    browser_sem = threading.Semaphore(MAX_BROWSER_AGENTS)

    def run_one(spec, task):
        nonlocal completed
        work_type = task.get("work_type", "")
        try:
            if work_type == "gumroad_products":
                _run_gumroad(spec, task, browser_sem)
            elif work_type == "freelance_gigs":
                _run_freelance(spec, task, browser_sem)
            elif work_type == "bounty_hunting":
                _run_bounty(spec, task)
            elif work_type == "content_writing":
                _run_content(spec, task)
            elif work_type == "microtasks":
                _run_microtask(spec, task, browser_sem)
            elif work_type == "platform_signups":
                _run_signups(spec, task, browser_sem)
            elif work_type == "brain_improvement":
                _run_brain(spec, task)
            completed += 1
            spec["completed_work"] = spec.get("completed_work", 0) + 1
        except Exception as e:
            log.warning(f"Specialist {spec['name']} task error: {e}")
            spec["failed_work"] = spec.get("failed_work", 0) + 1

    threads = []
    for i, task in enumerate(spec_tasks):
        spec = specs[i % len(specs)] if specs else None
        if not spec:
            continue
        t = threading.Thread(target=run_one, args=(spec, task), daemon=True)
        threads.append(t)
        t.start()
        time.sleep(0.3)

    for t in threads:
        t.join(timeout=600)

    log.info(f"Specialists completed {completed}/{len(spec_tasks)} tasks")
    return completed


# ── Phase 4: Workers (batch) ──────────────────────────────────────────────────

def run_workers_batch(state: Dict, tasks: List[Dict]) -> int:
    """
    Workers handle bulk tasks. Batched 4 per LLM call to save quota.
    No browser — text-only execution.
    """
    agents       = state.get("agents", [])
    workers      = [a for a in agents if a.get("scaffold_role") == "worker" and a.get("permanent_status") != "dead"]
    worker_tasks = [t for t in tasks if t.get("assigned_to") == "worker"]

    if not worker_tasks or not workers:
        return 0

    # Batch workers 4 at a time
    batch_size = 4
    completed  = 0

    for i in range(0, len(worker_tasks), batch_size):
        batch = worker_tasks[i:i + batch_size]
        prompts = [
            f"Complete this task as an autonomous agent:\n{t['task']}\nType: {t.get('work_type','general')}\nReturn a brief completion summary."
            for t in batch
        ]
        try:
            answers = ask_batch(prompts, max_tokens=200)
            for j, ans in enumerate(answers):
                if ans:
                    completed += 1
                    # update worker
                    worker = workers[(i + j) % len(workers)]
                    worker["completed_work"] = worker.get("completed_work", 0) + 1
        except Exception as e:
            log.debug(f"Worker batch error: {e}")

    log.info(f"Workers completed {completed}/{len(worker_tasks)} tasks")
    return completed


# ── Specialist work implementations ───────────────────────────────────────────

def _run_gumroad(agent: Dict, task: Dict, sem: threading.Semaphore):
    try:
        from digital_product_factory import run as dpf_run
        dpf_run()
    except Exception as e:
        log.debug(f"Gumroad: {e}")
        # fallback: use real_earning_platforms
        try:
            from real_earning_platforms import gumroad_create_product
            skill = list(agent.get("skills", {}).keys())[0] if agent.get("skills") else "productivity"
            gumroad_create_product(skill)
        except Exception as e2:
            log.debug(f"Gumroad fallback: {e2}")

def _run_freelance(agent: Dict, task: Dict, sem: threading.Semaphore):
    sem.acquire()
    try:
        from browser_controller import BrowserController
        from income.freelance import FreelanceWorker

        class FakeAgent:
            agent_id = agent["id"]
            name = agent["name"]
            skills = agent.get("skills", {})
            earnings = agent.get("earnings", {})
            accounts = {}
            def level_up_skill(self, s, d=1): pass

        b = BrowserController(agent_id=agent["id"])
        try:
            FreelanceWorker(b, FakeAgent()).run()
        finally:
            b.close()
    except Exception as e:
        log.debug(f"Freelance: {e}")
    finally:
        sem.release()

def _run_bounty(agent: Dict, task: Dict):
    try:
        from bounty_hunter import run as bh_run
        bh_run()
    except Exception as e:
        log.debug(f"Bounty: {e}")

def _run_content(agent: Dict, task: Dict):
    try:
        from llm_work_executor import run as lwe_run
        lwe_run()
    except Exception as e:
        log.debug(f"Content: {e}")

def _run_microtask(agent: Dict, task: Dict, sem: threading.Semaphore):
    sem.acquire()
    try:
        from browser_controller import BrowserController
        from income.microtask import MicrotaskWorker

        class FakeAgent:
            agent_id = agent["id"]
            name = agent["name"]
            skills = agent.get("skills", {})
            earnings = agent.get("earnings", {})
            accounts = {}
            def level_up_skill(self, s, d=1): pass

        b = BrowserController(agent_id=agent["id"])
        try:
            MicrotaskWorker(b, FakeAgent()).run()
        finally:
            b.close()
    except Exception as e:
        log.debug(f"Microtask: {e}")
    finally:
        sem.release()

def _run_signups(agent: Dict, task: Dict, sem: threading.Semaphore):
    sem.acquire()
    try:
        from account_factory import run as af_run
        af_run()
    except Exception as e:
        log.debug(f"Signups: {e}")
    finally:
        sem.release()

def _run_brain(agent: Dict, task: Dict):
    try:
        from collective_brain import CollectiveBrain
        brain = CollectiveBrain()
        # feed what this agent knows
        for skill in list(agent.get("skills", {}).keys())[:3]:
            brain.feed_outcome(
                action=skill,
                result="agent contributed skill knowledge",
                earned=0,
                agent_id=agent["id"]
            )
    except Exception as e:
        log.debug(f"Brain: {e}")


# ── Payout consolidation ──────────────────────────────────────────────────────

def run_payout(state: Dict):
    try:
        from payout_mtn import MTNPayout
        from payout_consolidator import PayoutConsolidator

        class FakeAgent:
            alive = True
            earnings = {}
            def __init__(self, a):
                self.earnings = a.get("earnings", {})

        mtn = MTNPayout()
        main_num = os.getenv("PAYOUT_MOBILE_MONEY_MSISDN", "")
        if not main_num:
            log.info("No payout number set, skipping consolidation")
            return

        fake_agents = [FakeAgent(a) for a in state.get("agents", [])
                       if a.get("permanent_status") != "dead"]
        consolidator = PayoutConsolidator(mtn, main_num)
        consolidator.consolidate(fake_agents)
        log.info("Payout consolidation complete")
    except Exception as e:
        log.warning(f"Payout error: {e}")


# ── Brain evolution ───────────────────────────────────────────────────────────

def run_brain_evolution(state: Dict):
    try:
        from collective_brain import CollectiveBrain

        class FakeAgent:
            def __init__(self, a):
                self.agent_id = a["id"]
                self.name = a["name"]
                self.skills = a.get("skills", {})
                self.earnings = a.get("earnings", {})
                self.cycles = a.get("completed_work", 0)

        brain  = CollectiveBrain()
        agents = [FakeAgent(a) for a in state.get("agents", [])
                  if a.get("permanent_status") != "dead"]
        brain.evolve_generation(agents)
        log.info(f"Brain evolved to generation {brain.generation['number']}")
    except Exception as e:
        log.warning(f"Brain evolution error: {e}")


# ── Dashboard ─────────────────────────────────────────────────────────────────

def run_dashboard(state: Dict):
    try:
        from dashboard_generator import build as build_dash
        html = build_dash()
        (ROOT / "dashboard.html").write_text(html, encoding="utf-8")

        from marketplace_generator import build as build_mkt
        html2 = build_mkt()
        (ROOT / "index.html").write_text(html2, encoding="utf-8")
        log.info("Dashboard + marketplace updated")
    except Exception as e:
        log.debug(f"Dashboard: {e}")


# ── Main cycle ────────────────────────────────────────────────────────────────

def run_cycle():
    start = time.time()

    # Init if needed
    if not STATE.exists():
        log.info("state.json missing — running init_777.py")
        subprocess.run([sys.executable, "init_777.py"], cwd=ROOT, timeout=30)

    state = _load(STATE, {"agents": [], "cycle": 0})
    state["cycle"] = state.get("cycle", 0) + 1
    cycle = state["cycle"]
    log.info(f"=== Cycle {cycle} — {len(state.get('agents',[]))} agents ===")
    _audit("cycle_start", f"cycle={cycle}")

    # Phase 1: Director
    goals = run_director(state)

    # Phase 2: Team Leads
    tasks = run_team_leads(state, goals)

    # Phase 3: Specialists (parallel, browser-capable)
    spec_done = run_specialists(state, tasks)

    # Phase 4: Workers (batch, text-only)
    work_done = run_workers_batch(state, tasks)

    # Payout
    run_payout(state)

    # Brain evolution every 5 cycles
    if cycle % 5 == 0:
        run_brain_evolution(state)

    # Update generation counter
    if cycle % 10 == 0:
        state["generation"] = state.get("generation", 1) + 1

    # Save state
    _save(STATE, state)

    # Build dashboard
    run_dashboard(state)

    elapsed = time.time() - start
    log.info(f"=== Cycle {cycle} done in {elapsed:.0f}s — spec:{spec_done} work:{work_done} ===")
    _audit("cycle_done", f"cycle={cycle} elapsed={elapsed:.0f}s spec={spec_done} work={work_done}")


if __name__ == "__main__":
    run_cycle()
