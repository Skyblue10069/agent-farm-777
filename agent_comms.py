"""Agent Communications — agents talk to each other.

File-based message bus. No external service. No cost.
Agents send messages, delegate tasks, share discoveries, and form teams.

Message types:
  task_request   — agent A asks agent B to do something
  task_result    — agent B replies with completed work
  discovery      — agent shares a found opportunity with others
  alert          — urgent signal (threat, big opportunity, death warning)
  collaboration  — invite to work together on a project
"""
from __future__ import annotations
import json, time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT    = Path(__file__).resolve().parent
STATE   = ROOT / "state.json"
INBOX   = ROOT / "agent_messages.json"      # shared message bus
TEAMS   = ROOT / "agent_teams.json"         # active collaborations
LOG     = ROOT / "agent_comms_log.jsonl"

MAX_MESSAGES = 10000   # rolling window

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

# ── send ──────────────────────────────────────────────────────────────────────

def send(from_id: str, to_id: str, msg_type: str, content: Dict) -> str:
    """Send a message from one agent to another. Returns message id."""
    bus = _load(INBOX, {"messages": []})
    msg_id = f"{from_id}-{int(time.time() * 1000)}"
    msg = {
        "id":       msg_id,
        "from":     from_id,
        "to":       to_id,
        "type":     msg_type,
        "content":  content,
        "at":       _now(),
        "read":     False,
    }
    bus["messages"].append(msg)
    # rolling window
    bus["messages"] = bus["messages"][-MAX_MESSAGES:]
    _save(INBOX, bus)
    _log({"action": "send", "from": from_id, "to": to_id, "type": msg_type, "id": msg_id})
    return msg_id


def broadcast(from_id: str, msg_type: str, content: Dict,
               max_recipients: int = 10) -> int:
    """Broadcast a message to the top agents by trust score."""
    state  = _load(STATE, {"agents": []})
    living = [a for a in state.get("agents", [])
              if a.get("permanent_status") != "dead" and a["id"] != from_id]
    # pick highest trust score agents
    living.sort(key=lambda a: float(a.get("trust_score", 0)), reverse=True)
    sent = 0
    for agent in living[:max_recipients]:
        send(from_id, agent["id"], msg_type, content)
        sent += 1
    return sent


# ── receive ───────────────────────────────────────────────────────────────────

def get_messages(agent_id: str, unread_only: bool = True) -> List[Dict]:
    """Get messages addressed to this agent."""
    bus  = _load(INBOX, {"messages": []})
    msgs = [m for m in bus["messages"]
            if m.get("to") == agent_id and (not unread_only or not m.get("read"))]
    # mark as read
    for m in bus["messages"]:
        if m.get("to") == agent_id:
            m["read"] = True
    _save(INBOX, bus)
    return msgs


# ── collaboration teams ───────────────────────────────────────────────────────

def form_team(leader_id: str, member_ids: List[str], goal: str) -> str:
    """Form a team of agents to work on a shared goal. Returns team id."""
    teams   = _load(TEAMS, {"teams": []})
    team_id = f"team-{leader_id[:8]}-{int(time.time())}"
    teams["teams"].append({
        "id":         team_id,
        "leader":     leader_id,
        "members":    member_ids,
        "goal":       goal,
        "formed_at":  _now(),
        "status":     "active",
        "deliverables": [],
    })
    _save(TEAMS, teams)

    # notify members
    for mid in member_ids:
        send(leader_id, mid, "collaboration", {
            "team_id": team_id,
            "goal":    goal,
            "role":    "member",
            "message": f"You've been invited to team {team_id}. Goal: {goal}",
        })
    _log({"action": "team_formed", "team_id": team_id, "leader": leader_id,
           "members": member_ids, "goal": goal[:80]})
    return team_id


def submit_to_team(team_id: str, agent_id: str, deliverable: str) -> None:
    """Agent submits work result to their team."""
    teams = _load(TEAMS, {"teams": []})
    for team in teams["teams"]:
        if team["id"] == team_id:
            team["deliverables"].append({
                "agent_id":    agent_id,
                "deliverable": deliverable[:2000],
                "submitted_at": _now(),
            })
            break
    _save(TEAMS, teams)
    _log({"action": "deliverable_submitted", "team_id": team_id, "agent_id": agent_id})


# ── orchestration: process all messages this cycle ───────────────────────────

def _process_discovery(agent: Dict, msg: Dict) -> None:
    """Agent receives a discovery from another agent and adds it to its own queue."""
    opp = msg["content"].get("opportunity")
    if not opp:
        return
    agent.setdefault("discovered_opportunities", [])
    agent["discovered_opportunities"].append({**opp, "source": "agent_comms"})
    agent["discovered_opportunities"] = agent["discovered_opportunities"][-100:]


def _process_task_request(agent: Dict, msg: Dict) -> None:
    """Agent receives a task request — add to its work queue."""
    task = msg["content"].get("task")
    if not task:
        return
    agent.setdefault("inbox_tasks", [])
    agent["inbox_tasks"].append({
        "from":    msg["from"],
        "task":    task,
        "msg_id":  msg["id"],
        "received_at": _now(),
    })
    agent["inbox_tasks"] = agent["inbox_tasks"][-20:]


def _auto_form_teams(agents: List[Dict]) -> int:
    """Auto-form skill-based teams where specialisation makes sense."""
    living  = [a for a in agents if a.get("permanent_status") != "dead"]
    teams   = _load(TEAMS, {"teams": []})
    active  = {m for t in teams.get("teams", []) if t.get("status") == "active"
                for m in t.get("members", [])}

    # skill buckets
    buckets: Dict[str, List[str]] = {}
    for agent in living:
        if agent["id"] in active:
            continue
        skills = list(agent.get("skills", {}).keys())
        top    = skills[0] if skills else "general"
        buckets.setdefault(top, []).append(agent["id"])

    formed = 0
    # pair a researcher with a writer and a coder into a team
    researchers = buckets.get("research", [])
    writers     = buckets.get("writing", [])
    coders      = buckets.get("code", []) or buckets.get("coding", [])

    while researchers and writers and coders and formed < 5:
        leader  = researchers.pop(0)
        members = [writers.pop(0), coders.pop(0)]
        form_team(leader, members,
                  "Research → write → publish: find paid opportunity, create deliverable, submit")
        formed += 1

    return formed


def main() -> None:
    state   = _load(STATE, {"agents": []})
    agents  = state.get("agents", [])
    agent_map = {a["id"]: a for a in agents}

    processed  = 0
    bus        = _load(INBOX, {"messages": []})
    unread     = [m for m in bus["messages"] if not m.get("read")]

    for msg in unread:
        agent = agent_map.get(msg.get("to"))
        if not agent or agent.get("permanent_status") == "dead":
            continue
        mtype = msg.get("type", "")
        if mtype == "discovery":
            _process_discovery(agent, msg)
        elif mtype == "task_request":
            _process_task_request(agent, msg)
        # mark read
        msg["read"] = True
        processed += 1

    _save(INBOX, bus)

    # auto-form new teams
    new_teams = _auto_form_teams(agents)

    _save(STATE, state)
    print(f"AGENT_COMMS: {processed} messages processed | {new_teams} new teams formed")


if __name__ == "__main__":
    main()
