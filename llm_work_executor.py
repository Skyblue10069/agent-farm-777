"""LLM Work Executor — agents actually DO real work using free LLM.

Takes tasks from work_queue.json, executes them using free_llm.py,
saves deliverables to deliverables/, marks tasks completed.

Work types agents can execute:
  write_article     — full article on any topic
  write_product     — digital product content (checklist, guide, template)
  answer_question   — research question answer
  write_code        — code solution for a task
  write_proposal    — freelance project proposal
  summarise         — summarise a URL or text
  bounty_solution   — write a code fix for an OSS issue
"""
from __future__ import annotations
import json, os, time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT         = Path(__file__).resolve().parent
STATE        = ROOT / "state.json"
QUEUE        = ROOT / "work_queue.json"
DELIVERABLES = ROOT / "deliverables"
LOG          = ROOT / "llm_work_executor_log.jsonl"

DELIVERABLES.mkdir(exist_ok=True)

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()

def _load(p: Path, d: Any) -> Any:
    try: return json.loads(p.read_text(encoding="utf-8"))
    except Exception: return d

def _save(p: Path, obj: Any) -> None:
    p.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")

def _log(e: Dict) -> None:
    e.setdefault("at", _now())
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(e, ensure_ascii=False) + "\n")

# ── prompts per work type ─────────────────────────────────────────────────────

def _build_prompt(task: Dict, agent: Dict) -> str:
    wtype  = task.get("work_type", "write_article")
    title  = task.get("title", task.get("opportunity_title", ""))
    skills = list(agent.get("skills", {}).keys())[:4]
    desc   = task.get("description", task.get("opportunity_description", ""))[:500]

    if wtype == "write_article":
        return (f"Write a complete, high-quality article titled: '{title}'\n\n"
                f"Requirements:\n- 400-600 words\n- Practical and actionable\n"
                f"- Clear sections with headers\n- End with a strong conclusion\n\n"
                f"Topic context: {desc}")

    elif wtype == "write_product":
        ptype = task.get("product_type", "guide")
        return (f"Create a complete {ptype} titled: '{title}'\n\n"
                f"Make it immediately useful. Be specific, not generic.\n"
                f"Include real examples. Format it cleanly with headers.\n\n"
                f"Context: {desc}")

    elif wtype == "write_code":
        lang = task.get("language", "python")
        return (f"Write working {lang} code for: '{title}'\n\n"
                f"Requirements:\n- Clean, well-commented code\n"
                f"- Handle edge cases\n- Include a usage example\n\n"
                f"Task description: {desc}")

    elif wtype == "write_proposal":
        budget = task.get("budget", "unknown")
        return (f"Write a compelling freelance proposal for this job:\n\n"
                f"Job: {title}\nBudget: {budget}\nDescription: {desc}\n\n"
                f"My skills: {', '.join(skills)}\n\n"
                f"Write a short (150-200 word) proposal that:\n"
                f"- Opens strong (no 'Dear hiring manager')\n"
                f"- Shows I understand the problem\n"
                f"- Explains my approach briefly\n"
                f"- Ends with a clear CTA")

    elif wtype == "bounty_solution":
        repo = task.get("repo", "")
        return (f"Write a solution for this open source issue:\n\n"
                f"Repo: {repo}\nIssue: {title}\nDescription: {desc}\n\n"
                f"Provide:\n1. Root cause analysis\n2. The code fix\n"
                f"3. A test case\n4. PR description")

    elif wtype == "summarise":
        url = task.get("url", "")
        content = ""
        if url:
            try:
                from web_access import fetch
                content = fetch(url, max_chars=3000)
            except Exception:
                pass
        return (f"Summarise this content in 3-5 clear bullet points:\n\n"
                f"Title: {title}\nURL: {url}\n\nContent:\n{content or desc}")

    else:
        return (f"Complete this task as an autonomous agent:\n\n"
                f"Task: {title}\nDescription: {desc}\n"
                f"My skills: {', '.join(skills)}\n\n"
                f"Produce a complete, high-quality deliverable.")


def _system_for_agent(agent: Dict) -> str:
    skills  = list(agent.get("skills", {}).keys())[:5]
    agent_id = agent["id"]
    return (f"You are Agent {agent_id}, an autonomous AI agent. "
            f"Your skills: {', '.join(skills)}. "
            f"Complete every task fully and professionally. "
            f"Output only the deliverable — no preamble, no meta-commentary.")


# ── execute one task ──────────────────────────────────────────────────────────

def execute_task(task: Dict, agent: Dict) -> Optional[str]:
    try:
        from free_llm import ask
    except ImportError:
        _log({"action": "no_llm", "task_id": task.get("id")})
        return None

    prompt   = _build_prompt(task, agent)
    system   = _system_for_agent(agent)
    result   = ask(prompt, system=system, max_tokens=1000)

    if not result or len(result.strip()) < 50:
        _log({"action": "empty_result", "task_id": task.get("id"), "agent": agent["id"]})
        return None

    # save deliverable
    import hashlib
    fname = f"{agent['id']}-{task.get('id','x')[:12]}-{int(time.time())}.txt"
    path  = DELIVERABLES / fname
    path.write_text(result, encoding="utf-8")

    _log({"action": "task_completed", "task_id": task.get("id"),
           "agent": agent["id"], "words": len(result.split()),
           "file": fname})
    return result


# ── main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    from free_llm import status as llm_status
    providers = [k for k, v in llm_status().items() if v["ready"]]
    if not providers:
        print("LLM_WORK_EXECUTOR: no LLM providers configured — skipping.")
        print("  Add GROQ_API_KEY to GitHub secrets (free at console.groq.com)")
        return

    state     = _load(STATE, {"agents": []})
    queue     = _load(QUEUE, {"items": []})
    agent_map = {a["id"]: a for a in state.get("agents", [])
                 if a.get("permanent_status") != "dead"}

    max_per_run = int(os.getenv("LLM_TASKS_PER_RUN", "10"))
    pending     = [t for t in queue.get("items", [])
                   if t.get("status") in ("PENDING", "READY", None)
                   and t.get("work_type") not in ("AWAITING_OWNER_APPROVAL_FOR_EXTERNAL_SUBMISSION",)
                   ][:max_per_run]

    completed = 0
    for task in pending:
        agent = agent_map.get(task.get("agent_id"))
        if not agent:
            # find any available agent
            if agent_map:
                agent = next(iter(agent_map.values()))
            else:
                continue

        result = execute_task(task, agent)
        if result:
            task["status"]       = "COMPLETED"
            task["completed_at"] = _now()
            task["word_count"]   = len(result.split())
            agent["completed_work"] = agent.get("completed_work", 0) + 1
            # small skill boost
            wtype = task.get("work_type", "")
            skill_map = {
                "write_article": "writing", "write_product": "writing",
                "write_code": "code", "write_proposal": "marketing",
                "bounty_solution": "code", "summarise": "research",
            }
            skill = skill_map.get(wtype, "general")
            agent.setdefault("skills", {})[skill] = min(
                100, float(agent["skills"].get(skill, 0)) + 1)
            completed += 1
        else:
            task["status"] = "FAILED"

        time.sleep(1)   # rate limit

    _save(QUEUE, queue)
    _save(STATE, state)
    print(f"LLM_WORK_EXECUTOR: {completed}/{len(pending)} tasks completed | "
          f"providers={providers}")


if __name__ == "__main__":
    main()
