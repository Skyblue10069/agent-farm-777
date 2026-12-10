"""Agent Scaffolding System — structured intelligence for 7777 agents.

Roles:
  director    (1)    — strategic decisions, resource allocation
  team_lead   (10)   — manage teams, break goals into tasks
  specialist  (100)  — researchers, writers, coders, marketers
  worker      (7666) — execute tasks assigned by specialists

Token budget (Groq 14,400 req/day, ~2400 per 4hr cycle):
  director    →  10 calls
  team_leads  → 100 calls (10 each)
  specialists → 500 calls (5 each)
  workers     → 1790 calls shared (~0.24 each — batched smartly)

Pipelines:
  research → write → review → publish
  discover → propose → execute → deliver
  analyse  → plan   → build  → test
"""
from __future__ import annotations
import json, os, random, time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT      = Path(__file__).resolve().parent
STATE     = ROOT / "state.json"
SCAFFOLD  = ROOT / "scaffold_state.json"
QUEUE     = ROOT / "work_queue.json"
LOG       = ROOT / "scaffold_log.jsonl"

ROLE_LIMITS = {
    "director":   10,
    "team_lead":  10,
    "specialist":  5,
    "worker":      1,
}

SPECIALIST_TYPES = ["researcher", "writer", "coder", "marketer", "publisher"]

# ── helpers ───────────────────────────────────────────────────────────────────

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

def _ask(prompt: str, system: str = "", max_tokens: int = 600) -> str:
    try:
        from free_llm import ask
        return ask(prompt, system=system or "You are an autonomous AI agent.", max_tokens=max_tokens)
    except Exception:
        return ""

def _ask_json(prompt: str, system: str = "", max_tokens: int = 600) -> Dict:
    try:
        from free_llm import ask_json
        return ask_json(prompt, system=system or "You are an autonomous AI agent.", max_tokens=max_tokens)
    except Exception:
        return {}

# ── role assignment ───────────────────────────────────────────────────────────

def assign_roles(agents: List[Dict]) -> Dict[str, int]:
    """Assign roles to all agents based on trust score and skills. Returns count per role."""
    living = [a for a in agents if a.get("permanent_status") != "dead"]
    living.sort(key=lambda a: float(a.get("trust_score", 0)), reverse=True)

    scaffold = _load(SCAFFOLD, {"roles": {}, "teams": {}, "budgets": {}})
    roles    = scaffold.setdefault("roles", {})
    counts   = {"director": 0, "team_lead": 0, "specialist": 0, "worker": 0}

    for i, agent in enumerate(living):
        aid = agent["id"]
        if i == 0:
            role = "director"
        elif i < 11:
            role = "team_lead"
        elif i < 111:
            # assign specialist type based on top skill
            skills = list(agent.get("skills", {}).keys())
            top    = skills[0].lower() if skills else "general"
            stype  = "researcher" if "research" in top else \
                     "writer"     if "writ" in top else \
                     "coder"      if "code" in top or "dev" in top else \
                     "marketer"   if "market" in top else \
                     SPECIALIST_TYPES[i % len(SPECIALIST_TYPES)]
            role   = f"specialist_{stype}"
        else:
            role = "worker"

        if roles.get(aid) != role:
            roles[aid] = role
            agent["scaffold_role"] = role
            counts[role.split("_")[0]] = counts.get(role.split("_")[0], 0) + 1
        else:
            agent["scaffold_role"] = role
            counts[role.split("_")[0]] = counts.get(role.split("_")[0], 0) + 1

    # form teams: each team_lead manages ~767 workers + ~9 specialists
    team_leads = [a for a in living if roles.get(a["id"]) == "team_lead"]
    teams      = scaffold.setdefault("teams", {})
    workers    = [a for a in living if roles.get(a["id"]) == "worker"]

    chunk_size = max(1, len(workers) // max(len(team_leads), 1))
    for i, lead in enumerate(team_leads):
        tid = f"team_{lead['id'][:8]}"
        team_workers = workers[i * chunk_size: (i + 1) * chunk_size]
        teams[tid] = {
            "lead":    lead["id"],
            "workers": [w["id"] for w in team_workers],
            "goal":    "",
        }

    _save(SCAFFOLD, scaffold)
    return counts


# ── token budget ──────────────────────────────────────────────────────────────

def get_budget(agent_id: str) -> int:
    """How many LLM calls this agent can make this cycle."""
    scaffold = _load(SCAFFOLD, {"roles": {}})
    role     = scaffold.get("roles", {}).get(agent_id, "worker")
    base     = role.split("_")[0]
    return ROLE_LIMITS.get(base, 1)


def spend_budget(agent_id: str, n: int = 1) -> bool:
    """Mark n calls spent. Returns False if over budget."""
    scaffold = _load(SCAFFOLD, {"budgets": {}})
    budgets  = scaffold.setdefault("budgets", {})
    used     = budgets.get(agent_id, 0)
    limit    = get_budget(agent_id)
    if used + n > limit:
        return False
    budgets[agent_id] = used + n
    _save(SCAFFOLD, scaffold)
    return True


def reset_budgets() -> None:
    """Reset all budgets at start of each cycle."""
    scaffold = _load(SCAFFOLD, {})
    scaffold["budgets"] = {}
    scaffold["cycle_started_at"] = _now()
    _save(SCAFFOLD, scaffold)


# ── director layer ────────────────────────────────────────────────────────────

def director_cycle(director: Dict, all_agents: List[Dict]) -> List[Dict]:
    """
    Director surveys the farm and sets strategic goals for team leads.
    Returns list of goal dicts: [{team_lead_id, goal, work_type, priority}]
    """
    if not spend_budget(director["id"]):
        return []

    n_living  = sum(1 for a in all_agents if a.get("permanent_status") != "dead")
    n_earning = sum(1 for a in all_agents if float(a.get("verified_revenue", 0)) > 0)
    total_rev = sum(float(a.get("verified_revenue", 0)) for a in all_agents)

    scaffold = _load(SCAFFOLD, {"teams": {}})
    teams    = scaffold.get("teams", {})
    team_leads = [a for a in all_agents if a.get("scaffold_role") == "team_lead"]

    prompt = f"""You are the director of an autonomous agent farm.
Farm status: {n_living} agents alive, {n_earning} earning, ${total_rev:.2f} total revenue.
Active teams: {len(teams)}

Your job: assign ONE clear goal to each team lead for this cycle.
Focus on what will generate real revenue fastest.

Available work types: write_article, write_product, write_code, write_proposal, bounty_solution, summarise

Respond with JSON array of goals:
[{{"team_lead_rank": 1, "goal": "...", "work_type": "...", "priority": 1-5}}]
Give {min(len(team_leads), 5)} goals max."""

    result = _ask_json(prompt, max_tokens=400)
    goals  = result if isinstance(result, list) else result.get("goals", [])

    _log({"action": "director_cycle", "agent": director["id"],
           "goals_set": len(goals), "total_rev": total_rev})
    return goals


# ── team lead layer ───────────────────────────────────────────────────────────

def team_lead_cycle(lead: Dict, goal: str, work_type: str,
                     specialists: List[Dict]) -> List[Dict]:
    """
    Team lead breaks a goal into concrete tasks for specialists.
    Returns list of task dicts.
    """
    if not spend_budget(lead["id"]):
        return []

    spec_skills = [list(s.get("skills", {}).keys())[:2] for s in specialists[:5]]

    prompt = f"""You are a team lead managing {len(specialists)} specialists.
Goal: {goal}
Work type: {work_type}
Specialist skills available: {spec_skills}

Break this goal into {min(len(specialists), 8)} specific tasks.
Each task should be completable in one LLM call.

Respond with JSON array:
[{{"task_title": "...", "work_type": "{work_type}", "description": "...", "skills_needed": ["..."]}}]"""

    result = _ask_json(prompt, max_tokens=500)
    tasks  = result if isinstance(result, list) else result.get("tasks", [])

    _log({"action": "team_lead_cycle", "agent": lead["id"],
           "goal": goal[:60], "tasks_created": len(tasks)})
    return tasks


# ── specialist layer ──────────────────────────────────────────────────────────

def specialist_cycle(specialist: Dict, task: Dict) -> Optional[str]:
    """
    Specialist executes a task with full LLM call and produces a deliverable.
    Returns the deliverable text.
    """
    if not spend_budget(specialist["id"]):
        return None

    stype  = specialist.get("scaffold_role", "specialist_writer").replace("specialist_", "")
    skills = list(specialist.get("skills", {}).keys())[:3]

    system = (f"You are a {stype} agent. Skills: {', '.join(skills)}. "
               f"Produce high-quality, complete work. No filler.")

    prompt = f"""Task: {task.get('task_title', task.get('title', ''))}
Description: {task.get('description', '')[:400]}
Work type: {task.get('work_type', 'write_article')}

Produce the complete deliverable now."""

    result = _ask(prompt, system=system, max_tokens=800)
    if result:
        _log({"action": "specialist_executed", "agent": specialist["id"],
               "task": task.get("task_title", "")[:40], "words": len(result.split())})
    return result if len(result.strip()) > 50 else None


# ── worker layer (batched) ────────────────────────────────────────────────────

def worker_batch_cycle(workers: List[Dict], template_task: Dict,
                        specialist_output: str) -> int:
    """
    Workers execute variations of a task using specialist output as template.
    ONE LLM call generates instructions for ALL workers in the batch.
    Returns count of workers that got work.
    """
    if not workers:
        return 0

    # pick one worker to make the LLM call on behalf of the batch
    caller = workers[0]
    if not spend_budget(caller["id"]):
        return 0

    batch_size = min(len(workers), 20)
    topics     = [w.get("skills", {}) for w in workers[:batch_size]]
    top_skills = list(set(
        s for skills in topics for s in list(skills.keys())[:1]
    ))[:10]

    prompt = f"""Generate {batch_size} task variations based on this template output:

Template: {specialist_output[:600]}

Create {batch_size} variations, each for a different angle/topic/skill.
Skill areas available: {top_skills}

Respond with JSON array of {batch_size} items:
[{{"title": "...", "variation_prompt": "...", "skill": "..."}}]"""

    result = _ask_json(prompt, max_tokens=800)
    variations = result if isinstance(result, list) else result.get("variations", [])

    if not variations:
        return 0

    # distribute variations to workers (no additional LLM calls)
    queue    = _load(QUEUE, {"items": []})
    assigned = 0
    for i, (worker, variation) in enumerate(zip(workers[:batch_size], variations)):
        if not isinstance(variation, dict):
            continue
        queue["items"].append({
            "id":          f"{worker['id']}-scaffold-{int(time.time())}-{i}",
            "agent_id":    worker["id"],
            "type":        "scaffold_task",
            "work_type":   template_task.get("work_type", "write_article"),
            "title":       variation.get("title", ""),
            "description": variation.get("variation_prompt", "")[:500],
            "status":      "PENDING",
            "created_at":  _now(),
            "source":      "scaffold",
        })
        worker["scaffold_task"] = variation.get("title", "")[:60]
        assigned += 1

    queue["items"] = queue["items"][-10000:]
    _save(QUEUE, queue)

    _log({"action": "worker_batch", "caller": caller["id"],
           "batch_size": batch_size, "assigned": assigned})
    return assigned


# ── ReAct loop (for specialists on complex tasks) ─────────────────────────────

def react_loop(agent: Dict, goal: str, max_steps: int = 3) -> str:
    """
    Reason + Act loop for complex multi-step tasks.
    Agent thinks → acts → observes → repeats.
    Uses one budget call per step.
    """
    history = []
    result  = ""

    for step in range(max_steps):
        if not spend_budget(agent["id"]):
            break

        context = "\n".join(f"Step {i+1}: {h}" for i, h in enumerate(history))
        prompt  = f"""Goal: {goal}
Previous steps:
{context if context else 'None yet'}

Step {step + 1}: What is the single best action to take right now?
Then take it and produce the output.

Respond with JSON: {{"thought": "...", "action": "...", "output": "..."}}"""

        step_result = _ask_json(prompt, max_tokens=600)
        if not step_result:
            break

        output = step_result.get("output", "")
        action = step_result.get("action", "")
        thought = step_result.get("thought", "")

        history.append(f"{action}: {output[:100]}")
        result  = output   # last step output is the final result

        _log({"action": "react_step", "agent": agent["id"],
               "step": step + 1, "thought": thought[:60]})

        # if output is substantial, we're done
        if len(output.split()) > 100:
            break

    return result


# ── pipeline chains ───────────────────────────────────────────────────────────

def run_pipeline(pipeline_name: str, agents_by_role: Dict[str, List[Dict]],
                  input_data: str) -> str:
    """
    Chain agents together. Output of each stage = input of next.
    
    Pipelines:
      research_to_publish : researcher → writer → publisher
      discover_to_earn    : researcher → marketer → writer
      code_to_bounty      : researcher → coder → writer (PR description)
    """
    pipelines = {
        "research_to_publish": ["researcher", "writer", "publisher"],
        "discover_to_earn":    ["researcher", "marketer", "writer"],
        "code_to_bounty":      ["researcher", "coder", "writer"],
    }

    stages = pipelines.get(pipeline_name, ["writer"])
    output = input_data

    for stage in stages:
        specialists = agents_by_role.get(f"specialist_{stage}", [])
        if not specialists:
            continue
        agent = specialists[0]   # pick first available
        task  = {
            "task_title":  f"{stage.title()} stage: {input_data[:60]}",
            "description": output[:600],
            "work_type":   "write_article",
        }
        stage_output = specialist_cycle(agent, task)
        if stage_output:
            output = stage_output
            _log({"action": "pipeline_stage", "pipeline": pipeline_name,
                   "stage": stage, "agent": agent["id"],
                   "output_words": len(stage_output.split())})

    return output


# ── main orchestration ────────────────────────────────────────────────────────

def main() -> None:
    state   = _load(STATE, {"agents": []})
    agents  = state.get("agents", [])
    living  = [a for a in agents if a.get("permanent_status") != "dead"]

    if not living:
        print("SCAFFOLD: no living agents")
        return

    # reset budgets for this cycle
    reset_budgets()

    # 1. assign roles
    counts = assign_roles(living)
    print(f"SCAFFOLD: roles assigned — {counts}")

    # build lookup maps
    agent_map      = {a["id"]: a for a in living}
    scaffold       = _load(SCAFFOLD, {"roles": {}, "teams": {}})
    roles          = scaffold.get("roles", {})
    agents_by_role: Dict[str, List[Dict]] = {}
    for a in living:
        r = roles.get(a["id"], "worker")
        agents_by_role.setdefault(r, []).append(a)

    # 2. director sets goals
    director_list = agents_by_role.get("director", [])
    goals         = []
    if director_list:
        goals = director_cycle(director_list[0], living)
        print(f"SCAFFOLD: director set {len(goals)} goals")

    # 3. team leads break goals into tasks
    all_tasks: List[Dict] = []
    team_leads = agents_by_role.get("team_lead", [])
    for i, lead in enumerate(team_leads[:len(goals)]):
        goal_obj    = goals[i] if i < len(goals) else {"goal": "create a digital product", "work_type": "write_product"}
        specialists = [a for a in living if "specialist" in roles.get(a["id"], "")]
        tasks       = team_lead_cycle(lead, goal_obj.get("goal", ""), 
                                       goal_obj.get("work_type", "write_article"),
                                       specialists)
        all_tasks.extend(tasks)
    print(f"SCAFFOLD: {len(all_tasks)} tasks from team leads")

    # 4. specialists execute tasks (full LLM calls)
    specialist_outputs: List[str] = []
    all_specialists = [a for a in living if "specialist" in roles.get(a["id"], "")]
    for i, task in enumerate(all_tasks[:len(all_specialists)]):
        specialist = all_specialists[i % max(len(all_specialists), 1)]
        output     = specialist_cycle(specialist, task)
        if output:
            specialist_outputs.append(output)
    print(f"SCAFFOLD: {len(specialist_outputs)} specialist deliverables")

    # 5. run pipelines for top opportunities
    pipeline_runs = 0
    if specialist_outputs:
        top_output = specialist_outputs[0]
        for pipeline in ["research_to_publish", "discover_to_earn"]:
            result = run_pipeline(pipeline, agents_by_role, top_output[:300])
            if result and len(result.split()) > 50:
                pipeline_runs += 1
    print(f"SCAFFOLD: {pipeline_runs} pipeline(s) completed")

    # 6. workers get batched tasks (one LLM call → work for many workers)
    workers       = agents_by_role.get("worker", [])
    total_assigned = 0
    if workers and all_tasks and specialist_outputs:
        # batch workers in groups of 20
        batch_template = all_tasks[0] if all_tasks else {"work_type": "write_article", "task_title": "Create content"}
        template_output = specialist_outputs[0] if specialist_outputs else "Write a helpful guide."
        for i in range(0, min(len(workers), 500), 20):
            batch = workers[i:i+20]
            assigned = worker_batch_cycle(batch, batch_template, template_output)
            total_assigned += assigned
            if total_assigned > 200:   # cap per cycle
                break
    print(f"SCAFFOLD: {total_assigned} workers assigned tasks")

    _save(STATE, state)
    print(f"SCAFFOLD: cycle complete — "
          f"{len(goals)} goals, {len(all_tasks)} tasks, "
          f"{len(specialist_outputs)} deliverables, "
          f"{total_assigned} workers queued")


if __name__ == "__main__":
    main()
