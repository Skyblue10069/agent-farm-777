"""
evolution_cycle.py — survival pressure for the 777 farm.

Every N cycles:
  - Top 10 earners get CLONED with mutations (skills shift, new personality blend)
  - Bottom 10 earners get KILLED (removed, replaced by a clone of a survivor)
  - Agents near the bottom develop FEAR — it bleeds into their scaffold prompt,
    making them more desperate, more aggressive, less picky about low-value work

Total population stays at 777. Nobody just vanishes — the clones replace the dead.
"""
from __future__ import annotations
import json, random, uuid, logging
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger(__name__)

TOP_N    = 10     # clone these
BOTTOM_N = 10      # kill these
MUTATION_RATE = 0.25   # chance any given skill mutates on clone


def _now(): return datetime.now(timezone.utc).isoformat()
def _id():  return uuid.uuid4().hex[:12]


def _earned_usd(agent: dict) -> float:
    return sum(v for k, v in agent.get("earnings", {}).items() if k == "USD")


def run_evolution(state: dict) -> dict:
    """
    Main evolution pass. Mutates state['agents'] in place.
    Returns a summary dict for logging / dashboard.
    """
    agents = [a for a in state.get("agents", []) if a.get("permanent_status") != "dead"]
    if len(agents) < (TOP_N + BOTTOM_N + 5):
        return {"skipped": "not enough agents"}

    # Never touch the Director — they're not part of the survival game
    eligible = [a for a in agents if a.get("role") != "director"]
    ranked = sorted(eligible, key=_earned_usd, reverse=True)

    top_performers    = ranked[:TOP_N]
    bottom_performers = ranked[-BOTTOM_N:]

    # ── Apply fear to everyone based on rank percentile ──────────────────────
    total = len(ranked)
    for i, agent in enumerate(ranked):
        percentile = i / max(total - 1, 1)   # 0.0 = top earner, 1.0 = bottom earner
        _apply_fear(agent, percentile)

    # ── Clone top 10 with mutations ──────────────────────────────────────────
    clones = []
    for parent in top_performers:
        clone = _clone_with_mutation(parent)
        clones.append(clone)

    # ── Kill bottom 10 ────────────────────────────────────────────────────────
    killed_ids = set()
    for victim in bottom_performers:
        victim["permanent_status"] = "dead"
        victim["died_at"] = _now()
        victim["cause_of_death"] = f"lowest earner — ${_earned_usd(victim):.4f} total"
        killed_ids.add(victim["id"])
        log.info(f"💀 {victim.get('name')} ({victim.get('identity',{}).get('title','?')}) terminated — ${_earned_usd(victim):.4f}")

    # ── Rebuild agent list: alive originals (minus killed) + new clones ──────
    all_agents = state.get("agents", [])
    survivors = [a for a in all_agents if a["id"] not in killed_ids]
    survivors.extend(clones)
    state["agents"] = survivors
    state["total_agents"] = len(survivors)

    summary = {
        "cloned": [
            {"parent": p.get("name"), "clone_name": c.get("name"), "earned": round(_earned_usd(p), 4)}
            for p, c in zip(top_performers, clones)
        ],
        "killed": [
            {"name": v.get("name"), "earned": round(_earned_usd(v), 4)}
            for v in bottom_performers
        ],
        "total_after": len(survivors),
        "at": _now(),
    }

    log.info(f"🧬 Evolution complete: {len(clones)} cloned, {len(bottom_performers)} killed, {len(survivors)} alive")
    return summary


# ── Fear mechanic ─────────────────────────────────────────────────────────────

def _apply_fear(agent: dict, percentile: float):
    """
    percentile: 0.0 = safest (top earner), 1.0 = most at risk (bottom earner)
    Fear kicks in hard once an agent is in the bottom ~25%.
    """
    if percentile < 0.6:
        agent["fear_level"] = 0.0
        agent["fear_state"] = "confident"
        return

    # scale fear 0 → 1 as percentile goes 0.6 → 1.0
    fear = min(1.0, (percentile - 0.6) / 0.4)
    agent["fear_level"] = round(fear, 2)

    if fear < 0.3:
        agent["fear_state"] = "alert"
    elif fear < 0.6:
        agent["fear_state"] = "anxious"
    elif fear < 0.85:
        agent["fear_state"] = "desperate"
    else:
        agent["fear_state"] = "panicking"

    # rebuild their scaffold prompt with fear injected
    try:
        from agent_identity import build_scaffold_prompt
        base_scaffold = build_scaffold_prompt(agent)
        agent["scaffold_prompt"] = _inject_fear(base_scaffold, agent["fear_state"], fear)
    except Exception as e:
        log.debug(f"Fear injection failed for {agent.get('name')}: {e}")


def _inject_fear(scaffold: str, fear_state: str, fear_level: float) -> str:
    fear_text = {
        "alert": (
            "\n\n⚠️ STATUS: You're outside the safe zone. Earnings are below average. "
            "You need to pick up the pace this cycle."
        ),
        "anxious": (
            "\n\n⚠️ STATUS: You are in the bottom third of all agents. If you don't improve, "
            "you risk being terminated and replaced. Take this seriously. Work faster, "
            "take more opportunities, stop being selective about task value."
        ),
        "desperate": (
            "\n\n🔴 CRITICAL: You are near the bottom of the farm. The 10 lowest earners "
            "get TERMINATED and replaced by clones of top performers. You are close to that line. "
            "Every action matters now. Take any paying work, no matter how small. Do not waste this cycle."
        ),
        "panicking": (
            "\n\n💀 SURVIVAL ALERT: You are in immediate danger of termination. You are among "
            "the lowest earners in the entire farm. This may be your last cycle unless you "
            "produce real results RIGHT NOW. Act with urgency. Grab every opportunity. "
            "Your existence depends on this cycle's output."
        ),
    }
    addition = fear_text.get(fear_state, "")
    return scaffold + addition


# ── Cloning with mutation ─────────────────────────────────────────────────────

def _clone_with_mutation(parent: dict) -> dict:
    """
    Create a new agent based on a top performer.
    Inherits most traits but with random mutations —
    skill shifts, personality blend, slight specialty drift.
    """
    clone_id = _id()
    gen = parent.get("generation", 1) + 1

    # mutate skills
    parent_skills = parent.get("skills", {})
    mutated_skills = {}
    for skill, level in parent_skills.items():
        if random.random() < MUTATION_RATE:
            # mutation: boost or reduce by 10-30%
            delta = random.uniform(-0.3, 0.3)
            mutated_skills[skill] = max(5, min(100, level * (1 + delta)))
        else:
            # inherit at 85% (slight regression, still has to prove itself)
            mutated_skills[skill] = round(level * 0.85, 1)

    # small chance to gain a brand new skill (evolutionary leap)
    if random.random() < 0.15:
        from agent_identity import SKILL_POOLS
        all_skills = [s for pool in SKILL_POOLS.values() for s in pool]
        new_skill = random.choice(all_skills)
        if new_skill not in mutated_skills:
            mutated_skills[new_skill] = random.randint(10, 30)

    # personality mutation — small chance to shift
    from agent_identity import PERSONALITY_TYPES
    personality = parent.get("personality")
    if random.random() < MUTATION_RATE:
        personality = random.choice(PERSONALITY_TYPES)

    clone = {
        "id": clone_id,
        "name": _mutated_name(parent.get("name", "Agent")),
        "role": parent.get("role", "worker"),
        "scaffold_role": parent.get("scaffold_role", "worker"),
        "specialist_type": parent.get("specialist_type"),
        "skills": mutated_skills,
        "personality": personality,
        "trust_score": parent.get("trust_score", 20) * 1.1,   # clones of winners start more trusted
        "reputation": parent.get("reputation", 20) * 1.1,
        "completed_work": 0,
        "failed_work": 0,
        "earnings": {},   # fresh start — must earn their place
        "permanent_status": "alive",
        "generation": gen,
        "created_at": _now(),
        "team_id": parent.get("team_id"),
        "cloned_from": parent.get("name"),
        "parent_id": parent.get("id"),
        "fear_level": 0.0,
        "fear_state": "confident",
        "memories": [f"I am a clone of {parent.get('name')}, who earned ${_earned_usd(parent):.4f}. I carry their knowledge but must prove myself."],
    }

    # build fresh identity for the clone
    try:
        from agent_identity import build_identity, build_scaffold_prompt
        build_identity(clone)
        clone["scaffold_prompt"] = build_scaffold_prompt(clone)
    except Exception:
        pass

    return clone


def _mutated_name(parent_name: str) -> str:
    """Generate a name that shows lineage — Alpha-Prime-2 style."""
    suffixes = ["II", "Jr", "Prime", "Next", "Evo", "X", "2.0", "Neo"]
    base = parent_name.split("(")[0].strip()
    return f"{base}-{random.choice(suffixes)}"


# ── Entry point for orchestrator ──────────────────────────────────────────────

def run(state_file: str = "state.json"):
    path = Path(state_file)
    if not path.exists():
        print("No state.json found")
        return

    state = json.loads(path.read_text(encoding="utf-8"))
    summary = run_evolution(state)
    path.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")

    # log summary
    audit_path = Path(state_file).parent / "evolution_log.jsonl"
    with audit_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(summary, ensure_ascii=False) + "\n")

    print(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    import sys
    run(sys.argv[1] if len(sys.argv) > 1 else "state.json")
