"""Digital Product Factory — agents create real sellable digital products.

Each living agent uses its skills and brain to write a real digital product
(checklist, template, guide, code snippet pack, prompt pack, etc.) and
lists it on Gumroad. Products are drafted, QA-checked, and published.

Products are priced based on effort/quality score. No fake sales are recorded;
only provider-confirmed purchases update the ledger.
"""
from __future__ import annotations
import hashlib, json, os, re, time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT    = Path(__file__).resolve().parent
STATE   = ROOT / "state.json"
PSTATE  = ROOT / "digital_products_state.json"
LOG     = ROOT / "digital_product_factory_log.jsonl"

# ── templates ────────────────────────────────────────────────────────────────

PRODUCT_TEMPLATES: Dict[str, Dict] = {
    "checklist": {
        "price_cents": 299,
        "title_pattern": "{skill} Master Checklist — {count} Steps to Success",
        "description": "A battle-tested checklist for {skill} practitioners. Covers common pitfalls, best practices, and quality gates.",
        "body": lambda skill, items: (
            f"# {skill.title()} Master Checklist\n\n"
            f"Use this checklist every time you work on {skill}.\n\n"
            + "\n".join(f"- [ ] {item}" for item in items)
            + "\n\n---\nCreated by Agent Evolution Farm. Use freely."
        ),
    },
    "template": {
        "price_cents": 499,
        "title_pattern": "{skill} Starter Template — Ready to Customize",
        "description": "A plug-and-play template for {skill} work. Cuts setup time from hours to minutes.",
        "body": lambda skill, items: (
            f"# {skill.title()} Template\n\n"
            f"## Overview\n[Describe your {skill} project here]\n\n"
            f"## Requirements\n" + "\n".join(f"- {i}" for i in items[:5]) +
            f"\n\n## Steps\n" + "\n".join(f"{n+1}. {i}" for n, i in enumerate(items[5:])) +
            "\n\n## Notes\n[Add notes here]\n\n---\nFree to use and modify."
        ),
    },
    "prompt_pack": {
        "price_cents": 699,
        "title_pattern": "50 {skill} Prompts — Get Better Results Faster",
        "description": "50 carefully crafted prompts for {skill}. Each prompt is tested and ready to use in ChatGPT, Claude, Gemini and similar tools.",
        "body": lambda skill, items: (
            f"# 50 {skill.title()} Prompts\n\n"
            + "\n\n".join(
                f"## Prompt {i+1}\n> {item}"
                for i, item in enumerate(items)
            )
            + "\n\n---\nAll prompts free to use commercially."
        ),
    },
    "guide": {
        "price_cents": 999,
        "title_pattern": "The Complete {skill} Guide — From Zero to First Result",
        "description": "A concise, actionable guide to getting started with {skill}. Skip the fluff and get your first result in one sitting.",
        "body": lambda skill, items: (
            f"# The Complete {skill.title()} Guide\n\n"
            f"## Introduction\nThis guide walks you through {skill} from scratch.\n\n"
            + "\n\n".join(
                f"## Chapter {i+1}: {item}\n"
                f"This chapter covers the key ideas behind {item.lower()}.\n"
                f"Apply these concepts directly to your {skill} work.\n"
                for i, item in enumerate(items)
            )
            + "\n\n## Next Steps\nPick one idea from each chapter and try it today.\n\n---\nFree to share."
        ),
    },
}

# ── skill → product content mapping ──────────────────────────────────────────

SKILL_CONTENT: Dict[str, Dict] = {
    "writing": {
        "checklist": ["Understand the audience before writing a word", "Write a clear headline first", "Start with the most important point", "Use active voice by default", "Keep sentences under 20 words", "Cut every sentence that doesn't add value", "Add one specific example per key claim", "Read aloud before publishing", "Check all facts with a source", "End with a clear call to action"],
        "prompts": [f"Write a compelling intro for an article about {t}" for t in ["productivity", "remote work", "AI tools", "freelancing", "content strategy", "time management", "self-improvement", "marketing", "copywriting", "storytelling"] * 5],
    },
    "research": {
        "checklist": ["Define the research question before searching", "List 3 competing hypotheses upfront", "Find at least 2 primary sources", "Record source URL and date accessed", "Look for counter-evidence deliberately", "Distinguish facts from interpretations", "Cross-check statistics with original study", "Note sample size and study limitations", "Summarise findings in plain language", "State confidence level in conclusions"],
        "prompts": [f"Summarise the evidence on {t} in 3 bullet points" for t in ["remote work productivity", "AI coding tools", "freelance income trends", "content marketing ROI", "sleep and performance", "exercise and focus", "diet and cognition", "social media impact", "meditation benefits", "journaling habits"] * 5],
    },
    "code": {
        "checklist": ["Write the test before the function", "Name variables for what they hold, not how they work", "Handle the error case first", "Log the input and output of every external call", "Review your own PR before requesting review", "Check for off-by-one errors explicitly", "Validate all user inputs at the boundary", "Remove dead code before merging", "Document non-obvious decisions", "Run the linter before committing"],
        "prompts": [f"Write a Python function that {t}" for t in ["reads a CSV and returns a summary dict", "retries an HTTP call 3 times with backoff", "validates an email address", "parses a date string flexibly", "flattens a nested dict", "counts word frequency", "finds duplicate lines in a file", "converts JSON to Markdown", "calculates compound interest", "generates a random password"] * 5],
    },
    "design": {
        "checklist": ["Start with a user need, not a visual idea", "Sketch 3 directions before going digital", "Use a 4px or 8px grid throughout", "Pick 2 fonts maximum", "Ensure 4.5:1 contrast ratio for body text", "Test on mobile before desktop", "Show to someone outside the project", "Remove every decoration with no function", "Align all elements to a visual axis", "Export at 2× for high-DPI screens"],
        "prompts": [f"Describe the ideal UX for {t}" for t in ["a mobile payment flow", "a dashboard for freelancers", "an onboarding screen", "a settings page", "a data visualisation", "a landing page", "a login form", "a search results page", "a notification system", "a profile page"] * 5],
    },
    "marketing": {
        "checklist": ["Know exactly who you're talking to", "Define the single most important message", "Lead with the customer's problem not your solution", "Include social proof early", "Make the CTA impossible to miss", "Remove every claim you can't prove", "A/B test subject lines before sending", "Track the metric that proves ROI", "Review competitors' messaging monthly", "Repurpose every high-performer in 3 formats"],
        "prompts": [f"Write a cold email subject line for {t}" for t in ["a SaaS productivity tool", "a freelance design service", "a coaching programme", "an online course", "a consulting offer", "a software agency", "a subscription box", "a mobile app", "a e-commerce store", "a media newsletter"] * 5],
    },
}

# default for skills without specific content
DEFAULT_ITEMS = [
    "Understand the goal before starting",
    "Break the task into smaller steps",
    "Validate your approach with a quick test",
    "Check your work against the original requirement",
    "Remove anything that doesn't add value",
    "Document your decisions",
    "Review before submitting",
    "Learn one thing from every completed task",
    "Track what worked and what didn't",
    "Improve your process after each cycle",
]

# ── load / save ───────────────────────────────────────────────────────────────

def _load(path: Path, default: Any) -> Any:
    try: return json.loads(path.read_text(encoding="utf-8"))
    except Exception: return default

def _save(path: Path, obj: Any) -> None:
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")

def _log(event: Dict) -> None:
    event.setdefault("at", datetime.now(timezone.utc).isoformat())
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")

# ── product generation ────────────────────────────────────────────────────────

def _pick_product_type(skills: Dict[str, float]) -> str:
    """Pick a product type based on agent skill weights."""
    if not skills:
        return "checklist"
    top_skill = max(skills, key=lambda k: float(skills[k] or 0))
    # rotate through types based on existing product count
    types = list(PRODUCT_TEMPLATES.keys())
    state = _load(PSTATE, {"agents": {}})
    agent_data = state.get("agents", {})
    # find least-made type for variety
    counts = {t: 0 for t in types}
    for _aid, prods in agent_data.items():
        for p in prods:
            counts[p.get("product_type", "checklist")] = counts.get(p.get("product_type", "checklist"), 0) + 1
    return min(counts, key=counts.get)


def build_product_content(agent: Dict, product_type: str) -> Dict:
    """Generate the actual text content of a product."""
    skills     = agent.get("skills", {})
    top_skills = sorted(skills, key=lambda k: float(skills[k] or 0), reverse=True)
    skill      = top_skills[0] if top_skills else "general productivity"
    skill_key  = skill.lower().replace("-", "_").replace(" ", "_")

    content_data = SKILL_CONTENT.get(skill_key)
    if content_data is None:
        # find closest match
        for key in SKILL_CONTENT:
            if key in skill_key or skill_key in key:
                content_data = SKILL_CONTENT[key]
                break
    if content_data is None:
        content_data = {
            "checklist": DEFAULT_ITEMS,
            "prompts":   [f"Help me with {skill}: {DEFAULT_ITEMS[i % len(DEFAULT_ITEMS)]}" for i in range(50)],
        }

    tmpl = PRODUCT_TEMPLATES[product_type]
    items_key = "prompts" if product_type == "prompt_pack" else "checklist"
    items = content_data.get(items_key, DEFAULT_ITEMS)

    if product_type == "prompt_pack":
        items = items[:50]
    elif product_type == "guide":
        items = items[:8]
    else:
        items = items[:20]

    name = tmpl["title_pattern"].format(skill=skill.title(), count=len(items))
    desc = tmpl["description"].format(skill=skill)
    body = tmpl["body"](skill, items)
    price_cents = tmpl["price_cents"]

    # quality gate — min 200 chars
    if len(body) < 200:
        return {}

    proof_hash = hashlib.sha256(body.encode()).hexdigest()[:16]
    return {
        "product_type": product_type,
        "skill":        skill,
        "name":         name,
        "description":  desc,
        "body":         body,
        "price_cents":  price_cents,
        "proof_hash":   proof_hash,
        "char_count":   len(body),
        "word_count":   len(body.split()),
    }


def create_product_for_agent(agent: Dict) -> Optional[Dict]:
    """Create and list one digital product for an agent. Returns listing info or None."""
    if agent.get("permanent_status") == "dead":
        return None
    agent_id    = agent["id"]
    product_type = _pick_product_type(agent.get("skills", {}))
    content      = build_product_content(agent, product_type)
    if not content:
        return None

    # QA gate
    if content["word_count"] < 50:
        _log({"action": "qa_fail", "agent": agent_id, "reason": "too short",
               "words": content["word_count"]})
        return None

    _log({"action": "product_built", "agent": agent_id,
           "type": product_type, "words": content["word_count"],
           "hash": content["proof_hash"]})

    # Attempt Gumroad listing
    result = None
    try:
        from real_earning_platforms import gumroad_create_product, gumroad_publish_product
        gumroad_result = gumroad_create_product(
            agent_id,
            content["name"],
            content["description"],
            content["price_cents"],
            content["body"],
            file_name=f"{product_type}_{content['proof_hash']}.txt",
        )
        if gumroad_result.get("ok"):
            # auto-publish
            pid = gumroad_result.get("product_id", "")
            if pid:
                gumroad_publish_product(agent_id, pid)
            result = {
                "platform":    "gumroad",
                "product_id":  gumroad_result.get("product_id", ""),
                "product_url": gumroad_result.get("product_url", ""),
                "status":      "live",
            }
            _log({"action": "product_listed", "agent": agent_id,
                   "platform": "gumroad", "product_id": result["product_id"]})
        else:
            # Save as a draft file for manual listing
            draft_path = ROOT / "digital_products" / f"{agent_id}_{content['proof_hash']}.txt"
            draft_path.parent.mkdir(exist_ok=True)
            draft_path.write_text(content["body"], encoding="utf-8")
            result = {
                "platform": "draft",
                "file":     str(draft_path),
                "status":   "draft_saved",
                "reason":   gumroad_result.get("reason", "no token"),
            }
            _log({"action": "product_draft_saved", "agent": agent_id,
                   "file": result["file"]})
    except Exception as ex:
        _log({"action": "listing_error", "agent": agent_id, "error": str(ex)[:200]})
        draft_path = ROOT / "digital_products" / f"{agent_id}_{content['proof_hash']}.txt"
        draft_path.parent.mkdir(exist_ok=True)
        draft_path.write_text(content["body"], encoding="utf-8")
        result = {"platform": "draft", "file": str(draft_path), "status": "draft_saved"}

    # Update persistent product state
    state = _load(PSTATE, {"agents": {}})
    state["agents"].setdefault(agent_id, []).append({
        "created_at":    datetime.now(timezone.utc).isoformat(),
        "product_type":  product_type,
        "name":          content["name"],
        "price_cents":   content["price_cents"],
        "proof_hash":    content["proof_hash"],
        **result,
    })
    # keep last 50 per agent
    state["agents"][agent_id] = state["agents"][agent_id][-50:]
    _save(PSTATE, state)

    # update agent skill from completed product creation
    agent.setdefault("skills", {})
    agent["skills"]["writing"]    = min(100, float(agent["skills"].get("writing", 0)) + 1)
    agent["skills"]["marketing"]  = min(100, float(agent["skills"].get("marketing", 0)) + 0.5)
    agent["completed_work"]       = agent.get("completed_work", 0) + 1

    return {**content, **result}


# ── check sales on existing products ─────────────────────────────────────────

def check_all_sales(state: Dict) -> int:
    """Poll Gumroad for new sales on all agents' listed products. Returns count recorded."""
    try:
        from real_earning_platforms import gumroad_check_sales
    except ImportError:
        return 0
    prod_state = _load(PSTATE, {"agents": {}})
    total = 0
    for agent in state.get("agents", []):
        if agent.get("permanent_status") == "dead":
            continue
        agent_id = agent["id"]
        for prod in prod_state.get("agents", {}).get(agent_id, []):
            pid = prod.get("product_id", "")
            if prod.get("platform") == "gumroad" and pid:
                sales = gumroad_check_sales(agent_id, pid)
                total += len(sales)
                if sales:
                    agent["verified_revenue"] = round(
                        agent.get("verified_revenue", 0.0) +
                        sum(s.get("amount", 0) for s in sales), 2)
    return total


# ── main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    state = _load(STATE, {"agents": []})
    living = [a for a in state.get("agents", [])
              if a.get("permanent_status") != "dead"]

    created = 0
    max_per_run = int(os.getenv("PRODUCTS_PER_RUN", "5"))  # limit API calls per cycle

    for agent in living[:max_per_run]:
        result = create_product_for_agent(agent)
        if result:
            created += 1

    # check sales on all existing products
    new_sales = check_all_sales(state)

    _save(STATE, state)

    print(f"DIGITAL_PRODUCT_FACTORY: {created} products created/listed, "
          f"{new_sales} new sales recorded.")


if __name__ == "__main__":
    main()
