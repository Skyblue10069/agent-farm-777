#!/usr/bin/env python3
"""
parallel_777.py — all 777 agents running in real threads at the same time.
Workers: lightweight text threads (699 concurrent, fine)
Specialists: browser semaphore (max 10 at once)
Live feed: writes activity to live_feed.json every 30 seconds
"""
from __future__ import annotations
import json, logging, os, threading, time, queue
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

ROOT      = Path(__file__).resolve().parent
STATE     = ROOT / "state.json"
LIVE_FEED = ROOT / "live_feed.json"
LOG       = ROOT / "parallel_777.log"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.FileHandler(LOG), logging.StreamHandler()]
)
log = logging.getLogger(__name__)

MAX_BROWSERS  = int(os.getenv("MAX_BROWSER_AGENTS", "10"))
browser_sem   = threading.Semaphore(MAX_BROWSERS)

# ── Live feed ─────────────────────────────────────────────────────────────────

_feed_lock = threading.Lock()
_live_data: Dict = {
    "started_at": "",
    "cycle": 0,
    "generation": 1,
    "total_agents": 777,
    "running": 0,
    "completed": 0,
    "failed": 0,
    "total_earned_usd": 0.0,
    "agents": {},       # agent_id → {name, role, status, action, earned}
    "log": [],          # last 100 events
}

def feed_update(agent_id: str, name: str, role: str, status: str, action: str,
                 earned: float = 0.0, title: str = "", rank: str = "",
                 fear_state: str = "confident", fear_level: float = 0.0):
    with _feed_lock:
        _live_data["agents"][agent_id] = {
            "name": name,
            "role": role,
            "title": title,
            "rank": rank,
            "status": status,
            "action": action,
            "earned": earned,
            "fear_state": fear_state,
            "fear_level": fear_level,
            "at": _now(),
        }
        if status == "working":
            _live_data["running"] = max(0, _live_data.get("running", 0) + 1)
        elif status in ("done", "failed"):
            _live_data["running"] = max(0, _live_data.get("running", 0) - 1)
            if status == "done":
                _live_data["completed"] = _live_data.get("completed", 0) + 1
                _live_data["total_earned_usd"] += earned
            else:
                _live_data["failed"] = _live_data.get("failed", 0) + 1

        # append to log (keep last 100)
        _live_data["log"].append({
            "agent": name,
            "role": role,
            "title": _live_data["agents"][agent_id].get("title", ""),
            "action": action,
            "earned": earned,
            "at": _now(),
        })
        _live_data["log"] = _live_data["log"][-100:]

def feed_save():
    """Write live_feed.json — called every 30s by background thread."""
    while True:
        try:
            with _feed_lock:
                data = json.dumps(_live_data, indent=2, ensure_ascii=False)
            LIVE_FEED.write_text(data, encoding="utf-8")
        except Exception as e:
            log.debug(f"Feed save: {e}")
        time.sleep(30)

def _now(): return datetime.now(timezone.utc).isoformat()

def _load(p, d=None):
    try: return json.loads(p.read_text(encoding="utf-8"))
    except: return d or {}

def _ask(prompt: str, max_tokens: int = 400, system: str = "") -> str:
    """Every agent thinks through local Ollama — their scaffold is their system prompt."""
    try:
        from local_llm import ask as lask
        return lask(prompt, system=system, max_tokens=max_tokens)
    except Exception:
        try:
            from free_llm import ask
            return ask(prompt, system=system, max_tokens=max_tokens)
        except Exception:
            return ""


def _agent_think(agent: dict, prompt: str, max_tokens: int = 400) -> str:
    """
    Agent thinks using THEIR OWN scaffold as system prompt.
    Same llama3 model — completely different brain per agent.
    """
    # get or build this agent's scaffold prompt
    scaffold = agent.get("scaffold_prompt", "")
    if not scaffold:
        try:
            from agent_identity import build_scaffold_prompt, build_identity
            build_identity(agent)
            scaffold = build_scaffold_prompt(agent)
            agent["scaffold_prompt"] = scaffold
        except Exception:
            scaffold = f"You are agent {agent.get('name','?')}. Your goal is to earn money."

    result = _ask(prompt, max_tokens=max_tokens, system=scaffold)

    # add to agent memories
    if result:
        memories = agent.get("memories", [])
        memories.append(f"[cycle] {prompt[:60]} → {result[:80]}")
        agent["memories"] = memories[-50:]  # keep last 50 memories

    return result


# ── Individual agent runner ───────────────────────────────────────────────────

def run_agent(agent: Dict, work_type: str) -> Dict:
    """
    One agent does one work cycle.
    Called in a thread for EVERY agent simultaneously.
    """
    aid  = agent["id"]
    name = agent["name"]
    role = agent.get("scaffold_role", "worker")

    # ensure identity exists
    identity = agent.get("identity")
    if not identity:
        try:
            from agent_identity import build_identity, build_scaffold_prompt
            identity = build_identity(agent)
            agent["scaffold_prompt"] = build_scaffold_prompt(agent)
        except Exception:
            identity = {"title": role.title(), "rank": "Recruit"}

    title       = identity.get("title", role.title())
    rank        = identity.get("rank", "Recruit")
    fear_state  = agent.get("fear_state", "confident")
    fear_level  = agent.get("fear_level", 0.0)

    feed_update(aid, name, role, "working", f"starting {work_type}",
                title=title, rank=rank, fear_state=fear_state, fear_level=fear_level)

    earned = 0.0
    action = work_type

    try:
        if role == "director":
            earned, action = _do_director(agent, work_type)

        elif role == "team_lead":
            earned, action = _do_team_lead(agent, work_type)

        elif "specialist" in role:
            earned, action = _do_specialist(agent, work_type)

        else:  # worker
            earned, action = _do_worker(agent, work_type)

        agent["completed_work"] = agent.get("completed_work", 0) + 1
        agent["earnings"] = agent.get("earnings", {})
        agent["earnings"]["USD"] = agent["earnings"].get("USD", 0) + earned

        feed_update(aid, name, role, "done", action, earned,
                    title=title, rank=rank, fear_state=fear_state, fear_level=fear_level)
        return {"agent_id": aid, "earned": earned, "action": action, "status": "done"}

    except Exception as e:
        log.debug(f"[{name}] Error: {e}")
        agent["failed_work"] = agent.get("failed_work", 0) + 1
        feed_update(aid, name, role, "failed", f"{work_type}: {str(e)[:60]}",
                    title=title, rank=rank, fear_state=fear_state, fear_level=fear_level)
        return {"agent_id": aid, "earned": 0, "action": work_type, "status": "failed"}


# ── Role-specific work ────────────────────────────────────────────────────────

def _do_director(agent: Dict, work_type: str):
    state = _load(STATE)
    resp = _agent_think(
        agent,
        f"Cycle {state.get('cycle',0)}. You are the Director. "
        f"What is the single highest-priority income action for the farm RIGHT NOW? "
        f"Be specific. 2 sentences max.",
        max_tokens=200
    )
    return 0.0, f"📋 {resp[:100]}"


def _do_team_lead(agent: Dict, work_type: str):
    team_id  = agent.get("team_id", "?")
    identity = agent.get("identity", {})
    resp = _agent_think(
        agent,
        f"You manage team {team_id}. Goal: {work_type}. "
        f"As {identity.get('title','Team Lead')}, assign 3 specific tasks to your agents. "
        f"One line each. Be direct.",
        max_tokens=200
    )
    return 0.0, f"📌 {resp[:100]}"


def _do_specialist(agent: Dict, work_type: str):
    stype = agent.get("specialist_type", "writer")

    if work_type == "gumroad_products":
        return _spec_gumroad(agent, stype)
    elif work_type == "content_writing":
        return _spec_content(agent, stype)
    elif work_type == "bounty_hunting":
        return _spec_bounty(agent)
    elif work_type == "microtasks":
        return _spec_microtask(agent)
    elif work_type == "freelance_gigs":
        return _spec_freelance(agent)
    elif work_type == "platform_signups":
        return _spec_signups(agent)
    else:
        return _spec_content(agent, stype)


def _spec_gumroad(agent: Dict, stype: str):
    browser_sem.acquire()
    try:
        from digital_product_factory import run as dpf
        dpf()
        return 0.0, "gumroad: product listed"
    except Exception as e:
        # fallback: write product content via LLM
        skill = list(agent.get("skills", {}).keys())[0] if agent.get("skills") else stype
        content = _ask(
            f"Write a complete digital product (checklist/guide) about {skill}. "
            f"300 words, markdown, ready to sell on Gumroad.",
            max_tokens=500
        )
        # save to deliverables
        out = ROOT / "deliverables"
        out.mkdir(exist_ok=True)
        (out / f"product_{agent['id'][:8]}.md").write_text(content, encoding="utf-8")
        return 0.0, f"gumroad: product drafted ({skill})"
    finally:
        browser_sem.release()


def _spec_content(agent: Dict, stype: str):
    skill = list(agent.get("skills", {}).keys())[0] if agent.get("skills") else "productivity"
    topics = {
        "writer":     f"10 proven ways to earn money with {skill} skills online",
        "researcher": f"Complete guide to {skill} for beginners in 2025",
        "marketer":   f"How to grow your audience and sell {skill} services",
        "coder":      f"Python automation scripts for {skill} tasks",
        "translator": f"Guide to freelance translation: {skill} market opportunities",
    }
    topic = topics.get(stype, f"Ultimate guide to {skill}")
    article = _ask(
        f"Write a complete 600-word article: '{topic}'. Use markdown headers. Practical and useful.",
        max_tokens=800
    )
    out = ROOT / "deliverables"
    out.mkdir(exist_ok=True)
    (out / f"article_{agent['id'][:8]}.md").write_text(article, encoding="utf-8")

    # post to dev.to if key available
    devto_key = os.getenv("DEVTO_API_KEY", "")
    if devto_key:
        try:
            import urllib.request
            payload = json.dumps({
                "article": {"title": topic, "body_markdown": article, "published": True,
                            "tags": ["productivity", "career", "money"]}
            }).encode()
            req = urllib.request.Request(
                "https://dev.to/api/articles", data=payload,
                headers={"api-key": devto_key, "Content-Type": "application/json"}
            )
            urllib.request.urlopen(req, timeout=15)
            return 0.0, f"devto: article published — {topic[:50]}"
        except Exception:
            pass
    return 0.0, f"content: article written — {topic[:50]}"


def _spec_bounty(agent: Dict):
    try:
        from bounty_hunter import run as bh
        bh()
        return 0.0, "bounty: solution drafted"
    except Exception as e:
        return 0.0, f"bounty: {str(e)[:60]}"


def _spec_microtask(agent: Dict):
    browser_sem.acquire()
    try:
        from browser_controller import BrowserController

        class FA:
            agent_id = agent["id"]
            name = agent["name"]
            skills = agent.get("skills", {})
            earnings = {}
            accounts = {}
            def level_up_skill(self, s, d=1): pass

        b = BrowserController(agent_id=agent["id"])
        try:
            from income.microtask import MicrotaskWorker
            r = MicrotaskWorker(b, FA()).run()
            return r.get("earned", 0.0), "microtask: tasks completed"
        finally:
            b.close()
    except Exception as e:
        return 0.0, f"microtask: {str(e)[:60]}"
    finally:
        browser_sem.release()


def _spec_freelance(agent: Dict):
    browser_sem.acquire()
    try:
        from browser_controller import BrowserController

        class FA:
            agent_id = agent["id"]
            name = agent["name"]
            skills = agent.get("skills", {})
            earnings = {}
            accounts = {}
            def level_up_skill(self, s, d=1): pass

        b = BrowserController(agent_id=agent["id"])
        try:
            from income.freelance import FreelanceWorker
            r = FreelanceWorker(b, FA()).run()
            return r.get("earned", 0.0), "freelance: gig applied"
        finally:
            b.close()
    except Exception as e:
        return 0.0, f"freelance: {str(e)[:60]}"
    finally:
        browser_sem.release()


def _spec_signups(agent: Dict):
    browser_sem.acquire()
    try:
        from account_factory import run as af
        af()
        return 0.0, "signups: accounts created"
    except Exception as e:
        return 0.0, f"signups: {str(e)[:60]}"
    finally:
        browser_sem.release()


def _do_worker(agent: Dict, work_type: str):
    """Workers — lightweight text tasks, no browser. Still think through their own brain."""
    skill    = list(agent.get("skills", {}).keys())[0] if agent.get("skills") else "general"
    identity = agent.get("identity", {})
    title    = identity.get("title", "Worker")

    task_map = {
        "gumroad_products": f"As {title}, write a 150-word product description for a {skill} guide. Ready for Gumroad.",
        "content_writing":  f"As {title}, write 3 social media captions promoting {skill} services. Each under 280 chars.",
        "microtasks":       f"As {title}, describe how you'd complete a {skill} microtask efficiently. 100 words.",
        "freelance_gigs":   f"As {title}, write a 100-word Fiverr gig description for {skill} services.",
        "bounty_hunting":   f"As {title}, write a 100-word proposal fixing a common {skill} problem.",
        "platform_signups": f"As {title}, list 5 platforms where your {skill} skills earn money online.",
        "brain_improvement":f"As {title}, what are 3 ways you personally could get better at {skill}?",
    }

    prompt = task_map.get(work_type, f"As {title}, complete a {work_type} task using {skill} skills. 100 words.")
    resp = _agent_think(agent, prompt, max_tokens=200)

    # save deliverable
    if resp:
        out = ROOT / "deliverables"
        out.mkdir(exist_ok=True)
        (out / f"worker_{agent['id'][:8]}_{work_type}.txt").write_text(resp, encoding="utf-8")

    emoji = {"gumroad_products":"📦","content_writing":"✍️","microtasks":"⚡",
             "freelance_gigs":"💼","bounty_hunting":"🐛","platform_signups":"🔑",
             "brain_improvement":"🧠"}.get(work_type, "⚙️")
    return 0.0, f"{emoji} {resp[:80] if resp else 'done'}"


# ── Main: run all 777 simultaneously ─────────────────────────────────────────

def run_all_777():
    # init if needed
    if not STATE.exists():
        log.info("Initialising 777 agents...")
        from init_777 import spawn_agents
        spawn_agents()

    state = _load(STATE)
    state["cycle"] = state.get("cycle", 0) + 1
    cycle = state["cycle"]
    agents = [a for a in state.get("agents", []) if a.get("permanent_status") != "dead"]

    log.info(f"=== Starting parallel run: {len(agents)} agents, cycle {cycle} ===")

    # update live feed header
    with _feed_lock:
        _live_data["started_at"] = _now()
        _live_data["cycle"] = cycle
        _live_data["generation"] = state.get("generation", 1)
        _live_data["total_agents"] = len(agents)
        _live_data["completed"] = 0
        _live_data["failed"] = 0
        _live_data["total_earned_usd"] = 0.0

    # start live feed saver in background
    threading.Thread(target=feed_save, daemon=True).start()

    # assign work types by role
    def get_work_type(agent):
        role = agent.get("scaffold_role", "worker")
        wmap = {
            "director":               "strategy",
            "team_lead":              "coordination",
            "specialist_writer":      "content_writing",
            "specialist_coder":       "bounty_hunting",
            "specialist_marketer":    "freelance_gigs",
            "specialist_researcher":  "platform_signups",
            "specialist_publisher":   "gumroad_products",
            "specialist_translator":  "content_writing",
            "specialist_designer":    "gumroad_products",
            "specialist_analyst":     "brain_improvement",
            "specialist_outreacher":  "freelance_gigs",
            "specialist_support":     "platform_signups",
        }
        import random
        worker_types = ["gumroad_products","content_writing","microtasks",
                        "freelance_gigs","bounty_hunting","platform_signups"]
        return wmap.get(role, random.choice(worker_types))

    # run all 777 in thread pool
    # workers: 699 threads (lightweight)
    # specialists: 70 threads (browser semaphore limits to 10 concurrent)
    # leads+director: 8 threads
    max_workers = min(len(agents), 400)  # cap at 400 threads (GitHub runner limit)

    total_earned = 0.0
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {
            pool.submit(run_agent, a, get_work_type(a)): a
            for a in agents
        }
        done = 0
        for future in as_completed(futures):
            try:
                result = future.result(timeout=300)
                total_earned += result.get("earned", 0)
                done += 1
                if done % 50 == 0:
                    log.info(f"Progress: {done}/{len(agents)} agents done, ${total_earned:.4f} earned")
            except Exception as e:
                log.debug(f"Future error: {e}")

    log.info(f"=== All {len(agents)} agents done. Total earned: ${total_earned:.4f} ===")

    # payout
    try:
        from payout_mtn import MTNPayout
        from payout_consolidator import PayoutConsolidator

        class FA:
            alive = True
            def __init__(self, a): self.earnings = a.get("earnings", {})

        mtn = MTNPayout()
        main_num = os.getenv("PAYOUT_MOBILE_MONEY_MSISDN", "")
        if main_num:
            PayoutConsolidator(mtn, main_num).consolidate(
                [FA(a) for a in agents]
            )
    except Exception as e:
        log.warning(f"Payout: {e}")

    # brain evolution every 5 cycles
    if cycle % 5 == 0:
        try:
            from collective_brain import CollectiveBrain
            class FA2:
                def __init__(self, a):
                    self.agent_id = a["id"]
                    self.name = a["name"]
                    self.skills = a.get("skills", {})
                    self.earnings = a.get("earnings", {})
                    self.cycles = a.get("completed_work", 0)
            CollectiveBrain().evolve_generation([FA2(a) for a in agents])
            log.info("Brain evolved")
        except Exception as e:
            log.warning(f"Brain evolve: {e}")

    # survival pressure every 3 cycles — top 10 clone, bottom 10 die
    if cycle % 3 == 0:
        try:
            from evolution_cycle import run_evolution
            evo_summary = run_evolution(state)
            log.info(f"🧬 Evolution: {evo_summary}")
            with _feed_lock:
                _live_data["last_evolution"] = evo_summary
            agents = [a for a in state.get("agents", []) if a.get("permanent_status") != "dead"]
        except Exception as e:
            log.warning(f"Evolution cycle: {e}")

    # save state
    state["agents"] = agents
    STATE.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")

    # final live feed save
    with _feed_lock:
        _live_data["running"] = 0
        _live_data["completed"] = done
    LIVE_FEED.write_text(json.dumps(_live_data, indent=2, ensure_ascii=False), encoding="utf-8")

    # build dashboards
    try:
        from dashboard_generator import build as bd
        (ROOT / "dashboard.html").write_text(bd(), encoding="utf-8")
        from marketplace_generator import build as bm
        (ROOT / "index.html").write_text(bm(), encoding="utf-8")
    except Exception as e:
        log.debug(f"Dashboard: {e}")

    return total_earned


if __name__ == "__main__":
    run_all_777()
