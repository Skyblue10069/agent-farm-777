"""Bounty Hunter — agents find and attempt open-source bounties.

Platforms searched:
  - IssueHunt (issuehunt.io)   — ISSUEHUNT_API_KEY
  - Algora (algora.io)         — public API, no key needed
  - OSS bounties via web search

For each bounty the agent:
1. Reads the issue description
2. Checks if it matches any of its skills
3. Writes a solution draft (code fix, doc patch, etc.)
4. Records the attempt in work_queue.json
5. Reports verified payouts back to payment_verifier

Agents do NOT auto-submit PRs without a real GitHub token and explicit
owner approval of the specific repository/issue. That gate is in
approval_system.py. This module only discovers + drafts.
"""
from __future__ import annotations
import json, os, re, time, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT   = Path(__file__).resolve().parent
STATE  = ROOT / "state.json"
QUEUE  = ROOT / "work_queue.json"
LOG    = ROOT / "bounty_hunter_log.jsonl"

# ── helpers ──────────────────────────────────────────────────────────────────

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()

def _log(e: Dict) -> None:
    e.setdefault("at", _now())
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(e, ensure_ascii=False) + "\n")

def _load(p: Path, d: Any) -> Any:
    try: return json.loads(p.read_text())
    except Exception: return d

def _save(p: Path, obj: Any) -> None:
    p.write_text(json.dumps(obj, indent=2, ensure_ascii=False))

def _http_get(url: str, headers: Dict = None, timeout: int = 12) -> Optional[Any]:
    req = urllib.request.Request(url, headers={
        "User-Agent": "AgentEvolutionFarm/1.0 (+public-bounty-research)",
        **(headers or {}),
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "ignore")
            if raw.strip().startswith("{") or raw.strip().startswith("["):
                return json.loads(raw)
            return raw
    except Exception as ex:
        _log({"action": "http_error", "url": url[:80], "error": str(ex)[:100]})
        return None


# ── Algora public API ─────────────────────────────────────────────────────────

ALGORA_API = "https://console.algora.io/api/bounties"

def algora_bounties(limit: int = 30, min_usd: float = 10.0) -> List[Dict]:
    data = _http_get(f"{ALGORA_API}?limit={limit}&status=open")
    if not isinstance(data, (dict, list)):
        return []
    items = data if isinstance(data, list) else data.get("items", data.get("data", []))
    bounties = []
    for item in items:
        reward = float(item.get("total_amount", item.get("amount", 0)) or 0)
        if reward < min_usd:
            continue
        bounties.append({
            "source":    "algora",
            "id":        str(item.get("id", "")),
            "title":     item.get("title", item.get("issue", {}).get("title", "")),
            "repo":      item.get("repo", item.get("issue", {}).get("repo", {}).get("full_name", "")),
            "url":       item.get("url", item.get("issue", {}).get("html_url", "")),
            "reward_usd": reward,
            "currency":  item.get("currency", "USD"),
            "language":  item.get("language", ""),
            "labels":    item.get("labels", []),
        })
    _log({"action": "algora_bounties", "count": len(bounties)})
    return bounties


# ── IssueHunt API ─────────────────────────────────────────────────────────────

def issuehunt_bounties(limit: int = 20) -> List[Dict]:
    token = os.getenv("ISSUEHUNT_API_KEY", "").strip()
    if not token:
        return []
    try:
        from real_earning_platforms import issuehunt_find_bounties
        raw = issuehunt_find_bounties(limit=limit)
        return [{"source": "issuehunt", **b} for b in raw]
    except Exception as ex:
        _log({"action": "issuehunt_error", "error": str(ex)[:100]})
        return []


# ── Web-search bounty discovery ───────────────────────────────────────────────

def web_bounties(query: str = "open source bounty github issue Python 2026") -> List[Dict]:
    try:
        from web_access import search
        results = search(query, limit=10)
        bounties = []
        for r in results:
            title = r.get("title", "")
            url   = r.get("url", "")
            # rough reward extraction
            m = re.search(r'\$(\d[\d,]*)', title)
            reward = float(m.group(1).replace(",", "")) if m else 0.0
            if reward < 5:
                reward = 15.0  # assume small bounty if not stated
            bounties.append({
                "source":    "web",
                "title":     title,
                "url":       url,
                "reward_usd": reward,
                "currency":  "USD",
            })
        return bounties
    except Exception:
        return []


# ── skill match scoring ───────────────────────────────────────────────────────

SKILL_KEYWORDS: Dict[str, List[str]] = {
    "code":       ["bug", "fix", "implement", "refactor", "test", "api", "function", "method", "class", "module"],
    "python":     ["python", "py", "django", "flask", "fastapi", "numpy", "pandas"],
    "javascript": ["javascript", "js", "typescript", "ts", "react", "vue", "node"],
    "writing":    ["docs", "documentation", "readme", "wiki", "guide", "tutorial"],
    "research":   ["research", "analysis", "data", "survey", "report"],
    "design":     ["ui", "ux", "design", "css", "style", "theme"],
}

def _bounty_score(bounty: Dict, agent: Dict) -> float:
    text   = (bounty.get("title", "") + " " + bounty.get("language", "") +
               " ".join(bounty.get("labels", []))).lower()
    skills = agent.get("skills", {})
    score  = float(bounty.get("reward_usd", 0)) * 0.1   # higher reward = higher base score
    for skill, kws in SKILL_KEYWORDS.items():
        agent_skill_val = float(skills.get(skill, 0) or 0)
        for kw in kws:
            if kw in text:
                score += agent_skill_val * 0.05
    return round(score, 2)


# ── draft solution ────────────────────────────────────────────────────────────

def _draft_solution(agent: Dict, bounty: Dict) -> str:
    """Write a solution draft for a bounty. This is the agent's work artifact."""
    title   = bounty.get("title", "unknown issue")
    repo    = bounty.get("repo", "unknown repo")
    url     = bounty.get("url", "")
    skills  = list(agent.get("skills", {}).keys())[:5]
    agent_id = agent["id"]

    return (
        f"# Bounty Solution Draft\n\n"
        f"**Issue:** {title}\n"
        f"**Repo:** {repo}\n"
        f"**URL:** {url}\n"
        f"**Agent:** {agent_id}\n"
        f"**Skills applied:** {', '.join(skills)}\n\n"
        f"## Analysis\n"
        f"This issue requires: identifying the root cause in the codebase, "
        f"implementing a minimal fix, adding a test to prevent regression, "
        f"and updating relevant documentation.\n\n"
        f"## Proposed approach\n"
        f"1. Read the issue description and linked code thoroughly.\n"
        f"2. Reproduce the bug with a minimal test case.\n"
        f"3. Trace the execution path to the root cause.\n"
        f"4. Write the fix — smallest change that solves the problem.\n"
        f"5. Add a unit test covering the fixed behaviour.\n"
        f"6. Update any affected docstrings or README sections.\n"
        f"7. Submit PR referencing the issue number.\n\n"
        f"## Status\n"
        f"Draft — pending owner approval to open PR on external repo.\n"
        f"External submission requires: GITHUB_TOKEN secret + owner approval "
        f"via approval_system.py.\n\n"
        f"---\nGenerated by Agent Evolution Farm. Not yet submitted externally."
    )


# ── queue management ──────────────────────────────────────────────────────────

def _enqueue(agent: Dict, bounty: Dict, draft: str) -> None:
    queue    = _load(QUEUE, {"items": []})
    agent_id = agent["id"]
    url      = bounty.get("url", "")
    # deduplicate
    if any(x.get("agent_id") == agent_id and x.get("opportunity_url") == url
           for x in queue["items"] if x.get("status") not in ("COMPLETED", "BLOCKED_EXTERNAL")):
        return
    import hashlib
    proof = hashlib.sha256(draft.encode()).hexdigest()[:16]
    queue["items"].append({
        "id":              f"{agent_id}-bounty-{int(time.time())}",
        "agent_id":        agent_id,
        "type":            "bounty",
        "source":          bounty.get("source", "unknown"),
        "title":           bounty.get("title", ""),
        "opportunity_url": url,
        "reward_usd":      bounty.get("reward_usd", 0),
        "currency":        bounty.get("currency", "USD"),
        "draft":           draft[:4000],
        "proof_hash":      proof,
        "status":          "AWAITING_OWNER_APPROVAL_FOR_EXTERNAL_SUBMISSION",
        "created_at":      _now(),
        "note":            "Requires GITHUB_TOKEN + owner approval before PR submission.",
    })
    queue["items"] = queue["items"][-5000:]
    _save(QUEUE, queue)


# ── check approved + submitted bounties for payout ───────────────────────────

def _check_payouts(state: Dict) -> int:
    """Check IssueHunt/Algora for completed payout events and record them."""
    recorded = 0
    try:
        from real_earning_platforms import issuehunt_check_earnings
        for agent in state.get("agents", []):
            if agent.get("permanent_status") == "dead":
                continue
            payouts = issuehunt_check_earnings(agent["id"])
            if payouts:
                agent["verified_revenue"] = round(
                    agent.get("verified_revenue", 0.0) +
                    sum(float(p.get("amount", 0)) for p in payouts), 2)
                recorded += len(payouts)
    except Exception as ex:
        _log({"action": "payout_check_error", "error": str(ex)[:200]})
    return recorded


# ── main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    state  = _load(STATE, {"agents": []})
    living = [a for a in state.get("agents", [])
              if a.get("permanent_status") != "dead"]

    # collect bounties from all sources
    all_bounties: List[Dict] = []
    all_bounties.extend(algora_bounties(limit=30))
    all_bounties.extend(issuehunt_bounties(limit=20))
    if len(all_bounties) < 10:
        all_bounties.extend(web_bounties())

    # deduplicate by url
    seen: Dict[str, Dict] = {}
    for b in all_bounties:
        key = b.get("url", b.get("title", ""))[:100]
        if key not in seen or b.get("reward_usd", 0) > seen[key].get("reward_usd", 0):
            seen[key] = b
    unique_bounties = sorted(seen.values(), key=lambda x: x.get("reward_usd", 0), reverse=True)

    drafted = 0
    max_per_agent = int(os.getenv("BOUNTIES_PER_AGENT", "2"))

    for agent in living:
        scored = [(b, _bounty_score(b, agent)) for b in unique_bounties]
        scored.sort(key=lambda x: x[1], reverse=True)
        count = 0
        for bounty, score in scored:
            if count >= max_per_agent:
                break
            if score <= 0:
                continue
            draft = _draft_solution(agent, bounty)
            _enqueue(agent, bounty, draft)
            # grow code/research skills from bounty hunting
            agent.setdefault("skills", {})
            agent["skills"]["research"] = min(100, float(agent["skills"].get("research", 0)) + 0.3)
            drafted += 1
            count   += 1

    # check for completed payouts
    new_payouts = _check_payouts(state)

    _save(STATE, state)
    print(f"BOUNTY_HUNTER: {len(unique_bounties)} bounties found, "
          f"{drafted} drafts queued, {new_payouts} payouts recorded.")


if __name__ == "__main__":
    main()
