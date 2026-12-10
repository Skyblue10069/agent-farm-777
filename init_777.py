#!/usr/bin/env python3
"""
init_777.py — spawns 777 agents into state.json.

Hierarchy for 777:
  1   director    — top-level strategy
  7   team_leads  — each manages a team of ~110
  70  specialists — researchers, writers, coders, marketers, publishers x14 each
  699 workers     — bulk execution

Run once: python init_777.py
"""
from __future__ import annotations
import json, random, string, uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT  = Path(__file__).resolve().parent
STATE = ROOT / "state.json"

TOTAL      = 777
N_DIRECTOR = 1
N_LEADS    = 7
N_SPECS    = 70
N_WORKERS  = TOTAL - N_DIRECTOR - N_LEADS - N_SPECS  # 699

SPECIALIST_TYPES = ["researcher","writer","coder","marketer","publisher",
                    "translator","designer","analyst","outreacher","support"]

SKILL_POOLS = {
    "researcher":  ["web_research","data_analysis","opportunity_scoring","market_research","fact_checking"],
    "writer":      ["article_writing","copywriting","product_writing","proposal_writing","seo_writing"],
    "coder":       ["python","javascript","automation","web_scraping","api_integration"],
    "marketer":    ["gumroad","social_media","email_marketing","seo","content_strategy"],
    "publisher":   ["gumroad_publishing","devto","medium","github_pages","marketplace"],
    "translator":  ["english_french","french_english","content_localization","proofreading","editing"],
    "designer":    ["canva","template_creation","thumbnail_design","ux_copy","visual_content"],
    "analyst":     ["opportunity_scoring","competitor_analysis","pricing_strategy","trend_analysis","metrics"],
    "outreacher":  ["cold_email","proposal_writing","client_communication","networking","follow_up"],
    "support":     ["customer_support","faq_writing","onboarding","documentation","helpdesk"],
}

def _now(): return datetime.now(timezone.utc).isoformat()
def _id():  return uuid.uuid4().hex[:12]

def _name(role, spec_type=None, idx=0):
    prefixes = ["Alpha","Beta","Gamma","Delta","Echo","Foxtrot","Zeta","Theta",
                "Kappa","Lambda","Sigma","Omega","Nova","Vega","Orion","Lyra",
                "Cetus","Draco","Hydra","Phoenix"]
    if role == "director":   return "Director-Prime"
    if role == "team_lead":  return f"Lead-{prefixes[idx % len(prefixes)]}"
    if role == "specialist": return f"{(spec_type or 'spec').title()}-{prefixes[idx % len(prefixes)]}-{idx}"
    return f"Worker-{idx:04d}"

def _skills(role, spec_type=None):
    if role == "director":
        return {"strategy":80,"resource_allocation":75,"goal_setting":70,"coordination":85}
    if role == "team_lead":
        return {"team_management":60,"task_delegation":55,"reporting":50,"coordination":60}
    if role == "specialist" and spec_type:
        pool = SKILL_POOLS.get(spec_type, SKILL_POOLS["writer"])
        return {s: random.randint(30,70) for s in pool}
    # worker — random starter skills
    pool = random.choice(list(SKILL_POOLS.values()))
    return {s: random.randint(5,30) for s in pool[:3]}

def spawn_agents():
    if STATE.exists():
        existing = json.loads(STATE.read_text(encoding="utf-8"))
        existing_count = len(existing.get("agents",[]))
        if existing_count >= TOTAL:
            print(f"state.json already has {existing_count} agents. skipping init.")
            return existing_count

    agents = []
    idx = 0

    # 1 director
    agents.append({
        "id": _id(), "name": _name("director"), "role": "director",
        "scaffold_role": "director",
        "skills": _skills("director"),
        "trust_score": 100.0, "reputation": 100.0,
        "completed_work": 0, "failed_work": 0,
        "earnings": {}, "permanent_status": "alive",
        "generation": 1, "created_at": _now(),
    })

    # 7 team leads
    for i in range(N_LEADS):
        agents.append({
            "id": _id(), "name": _name("team_lead", idx=i),
            "role": "team_lead", "scaffold_role": "team_lead",
            "skills": _skills("team_lead"),
            "trust_score": 70.0, "reputation": 70.0,
            "completed_work": 0, "failed_work": 0,
            "earnings": {}, "permanent_status": "alive",
            "generation": 1, "created_at": _now(),
            "team_id": f"team_{i}",
        })

    # 70 specialists (7 of each type)
    per_type = N_SPECS // len(SPECIALIST_TYPES)
    for t_idx, stype in enumerate(SPECIALIST_TYPES):
        for j in range(per_type):
            idx = t_idx * per_type + j
            agents.append({
                "id": _id(),
                "name": _name("specialist", stype, idx),
                "role": "specialist",
                "scaffold_role": f"specialist_{stype}",
                "specialist_type": stype,
                "skills": _skills("specialist", stype),
                "trust_score": 50.0, "reputation": 50.0,
                "completed_work": 0, "failed_work": 0,
                "earnings": {}, "permanent_status": "alive",
                "generation": 1, "created_at": _now(),
                "team_id": f"team_{t_idx % N_LEADS}",
            })

    # 699 workers
    for i in range(N_WORKERS):
        agents.append({
            "id": _id(), "name": _name("worker", idx=i),
            "role": "worker", "scaffold_role": "worker",
            "skills": _skills("worker"),
            "trust_score": 20.0, "reputation": 20.0,
            "completed_work": 0, "failed_work": 0,
            "earnings": {}, "permanent_status": "alive",
            "generation": 1, "created_at": _now(),
            "team_id": f"team_{i % N_LEADS}",
        })

    # build identities for all agents
    try:
        from agent_identity import build_identity, build_scaffold_prompt
        for agent in agents:
            build_identity(agent)
            agent["scaffold_prompt"] = build_scaffold_prompt(agent)
            agent["memories"] = []   # start with empty memories
        print(f"   Identities built for all {len(agents)} agents")
    except Exception as e:
        print(f"   Identity build skipped: {e}")

    state = {
        "schema_version": 2,
        "total_agents": len(agents),
        "agents": agents,
        "cycle": 0,
        "generation": 1,
        "initialized_at": _now(),
    }
    STATE.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"✅ Spawned {len(agents)} agents → state.json")
    print(f"   Director: 1 | Team Leads: {N_LEADS} | Specialists: {N_SPECS} | Workers: {N_WORKERS}")

    # print sample identities
    for a in agents[:5]:
        ident = a.get("identity", {})
        print(f"   {ident.get('display','?')} — {ident.get('personality','?')[:40]}")

    return len(agents)

if __name__ == "__main__":
    spawn_agents()
