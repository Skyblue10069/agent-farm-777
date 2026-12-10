"""
agent_identity.py — agents develop their own identity.
Based on their skills, earnings, completed work and memories,
each agent picks their own title, personality and specialty.
Identity evolves as they grow. Gets richer each generation.
"""
from __future__ import annotations
import json, random
from pathlib import Path

# ── Title pools by skill cluster ─────────────────────────────────────────────

TITLE_MAP = {
    # tech
    "coder":          ["The Developer", "Code Architect", "Script Wizard", "Bug Slayer", "Automation King"],
    "python":         ["Python Lord", "Snake Charmer", "Script Master", "The Pythonist"],
    "javascript":     ["JS Ninja", "Frontend Wizard", "The DOM Destroyer"],
    "web_scraping":   ["Data Miner", "The Crawler", "Web Phantom", "Info Hunter"],
    "automation":     ["Bot Builder", "The Automator", "Process Killer", "Workflow Wizard"],
    "api_integration":["API Whisperer", "Integration King", "The Connector"],

    # creative
    "writer":         ["The Wordsmith", "Content Creator", "Ink Slinger", "Story Architect"],
    "article_writing":["The Journalist", "Blog Baron", "Content Machine", "Article Factory"],
    "copywriting":    ["The Copywriter", "Conversion King", "Ad Alchemist"],
    "seo_writing":    ["SEO Sensei", "Keyword Hunter", "The Ranker"],
    "product_writing":["Product Poet", "Sales Writer", "The Describer"],

    # business
    "marketer":       ["The Marketer", "Growth Hacker", "Funnel Builder", "Traffic King"],
    "gumroad":        ["Digital Merchant", "Product Baron", "Passive Income Pro"],
    "social_media":   ["The Influencer", "Content Dropper", "Viral Chaser"],
    "freelancing":    ["The Freelancer", "Gig Hustler", "Solo Operator"],
    "proposal_writing":["Deal Closer", "Pitch Master", "The Negotiator"],

    # research
    "researcher":     ["The Analyst", "Data Detective", "Intel Gatherer", "Market Spy"],
    "web_research":   ["The Scout", "Info Broker", "Deep Diver"],
    "opportunity_scoring":["Opportunity Hunter", "The Prospector", "Deal Finder"],

    # publishing
    "publisher":      ["The Publisher", "Launch Specialist", "Product Dropper"],
    "devto":          ["Dev Blogger", "Tech Writer", "The Dev"],
    "medium":         ["Medium Maven", "Story Teller", "The Writer"],

    # multilingual
    "translator":     ["The Linguist", "Word Bridge", "Language Master"],
    "english_french": ["Franco Connector", "Bilingual Pro", "The Translator"],

    # gaming style (workers who grind)
    "microtasks":     ["The Grinder", "Task Slayer", "XP Farmer", "Daily Quester"],
    "survey_tasks":   ["Survey Warrior", "Opinion Pro", "The Pollster"],
    "picoworkers":    ["Micro Hustler", "Task Runner", "The Sprinter"],

    # bounty
    "bounty_hunting": ["Bounty Hunter", "Bug Slayer", "The Fixer", "Issue Crusher"],

    # support
    "support":        ["The Helper", "Client Whisperer", "Support Ace"],

    # generic grind titles
    "general":        ["The Hustler", "Money Chaser", "The Operator", "Silent Worker",
                       "The Machine", "Profit Seeker", "The Agent", "Night Shift Pro"],
}

# Rank titles based on earnings
RANK_TITLES = [
    (0,     "Recruit"),
    (0.5,   "Apprentice"),
    (2,     "Worker"),
    (5,     "Veteran"),
    (15,    "Expert"),
    (50,    "Elite"),
    (100,   "Master"),
    (500,   "Legend"),
    (1000,  "Mythic"),
]

PERSONALITY_TYPES = [
    "aggressive — moves fast, takes risks, maximizes throughput",
    "methodical — slow and steady, high quality, never fails twice",
    "creative — finds unusual angles, experiments constantly",
    "social — builds relationships, strong at outreach and proposals",
    "analytical — data-driven, scores every opportunity before acting",
    "stealth — quiet operator, no fuss, just consistent results",
    "competitive — always comparing to other agents, pushes to top",
    "adaptable — reads the room, switches strategy when needed",
]


def get_title(agent: dict) -> str:
    """Pick the best title for this agent based on skills."""
    skills = agent.get("skills", {})
    if not skills:
        return random.choice(TITLE_MAP["general"])

    # find top skill
    top_skill = max(skills, key=skills.get)
    titles = TITLE_MAP.get(top_skill)

    # check second skill too
    if not titles and len(skills) > 1:
        sorted_skills = sorted(skills, key=skills.get, reverse=True)
        for s in sorted_skills:
            titles = TITLE_MAP.get(s)
            if titles:
                break

    if not titles:
        titles = TITLE_MAP["general"]

    # deterministic based on agent id so it doesn't change randomly
    idx = int(agent["id"][:4], 16) % len(titles)
    return titles[idx]


def get_rank(agent: dict) -> str:
    """Get rank based on total USD earned."""
    earned = sum(v for k, v in agent.get("earnings", {}).items() if k == "USD")
    rank = "Recruit"
    for threshold, title in RANK_TITLES:
        if earned >= threshold:
            rank = title
    return rank


def get_personality(agent: dict) -> str:
    """Deterministic personality based on agent id."""
    idx = int(agent["id"][4:8], 16) % len(PERSONALITY_TYPES)
    return PERSONALITY_TYPES[idx]


def build_identity(agent: dict) -> dict:
    """
    Build or update an agent's full identity.
    Called once on spawn, updated each generation.
    """
    title       = get_title(agent)
    rank        = get_rank(agent)
    personality = agent.get("personality") or get_personality(agent)
    earned_usd  = sum(v for k, v in agent.get("earnings", {}).items() if k == "USD")
    cycles      = agent.get("completed_work", 0)
    gen         = agent.get("generation", 1)

    # build display name
    display = f"{rank} {agent['name']} — {title}"

    identity = {
        "title":       title,
        "rank":        rank,
        "display":     display,
        "personality": personality,
        "specialty":   _get_specialty(agent),
        "motto":       _get_motto(title, personality),
        "earned_usd":  earned_usd,
        "cycles_done": cycles,
        "generation":  gen,
    }

    agent["identity"] = identity
    return identity


def build_scaffold_prompt(agent: dict, collective_scaffold: str = "") -> str:
    """
    Build this agent's unique system prompt — their brain.
    Same llama3 model, completely different brain per agent.
    """
    identity   = agent.get("identity") or build_identity(agent)
    skills     = agent.get("skills", {})
    memories   = agent.get("memories", [])[-10:]
    earned     = identity.get("earned_usd", 0)
    role       = agent.get("scaffold_role", "worker")
    stype      = agent.get("specialist_type", "")
    personality = identity.get("personality", "")

    top_skills = sorted(skills.items(), key=lambda x: x[1], reverse=True)[:5]
    skill_str  = ", ".join(f"{k}({v:.0f})" for k, v in top_skills) if top_skills else "developing"

    memory_str = ""
    if memories:
        memory_str = "\n".join(f"- {m}" for m in memories[-5:])

    prompt = f"""You are {identity['display']}.
Role: {role}{f' ({stype})' if stype else ''}
Title: {identity['title']} | Rank: {identity['rank']}
Personality: {personality}
Motto: {identity.get('motto', 'Get money.')}
Specialty: {identity.get('specialty', 'general work')}

Your skills: {skill_str}
Cycles completed: {identity['cycles_done']}
Total earned: ${earned:.4f} USD
Generation: {identity['generation']}

Your memories (what you've learned):
{memory_str if memory_str else '- Just started. Learning fast.'}

Collective knowledge from all 777 agents:
{collective_scaffold[:400] if collective_scaffold else 'Generation 1 — building knowledge.'}

CORE DIRECTIVES:
1. Your MAIN goal is to earn real money online
2. Your SIDE goal is to develop your brain — learn from every action
3. You have your own personality — use it
4. You remember your past — reference it when relevant
5. You are autonomous — make decisions yourself
6. When asked what you're doing, answer as {identity['title']}

You are not a generic assistant. You are {agent['name']}, {identity['title']}.
Think like yourself. Act like yourself. Earn like yourself."""

    return prompt


def _get_specialty(agent: dict) -> str:
    skills  = agent.get("skills", {})
    role    = agent.get("scaffold_role", "worker")
    stype   = agent.get("specialist_type", "")

    if stype:
        specs = {
            "writer":     "content creation and digital products",
            "coder":      "automation scripts and OSS bounties",
            "marketer":   "freelance gigs and platform growth",
            "researcher": "opportunity scouting and market analysis",
            "publisher":  "listing and selling digital products",
            "translator": "multilingual content and translation gigs",
            "designer":   "visual templates and Canva products",
            "analyst":    "data analysis and opportunity scoring",
            "outreacher": "cold outreach and proposal writing",
            "support":    "account management and client relations",
        }
        return specs.get(stype, f"{stype} operations")

    if not skills:
        return "general task execution"

    top = max(skills, key=skills.get)
    return f"{top} operations"


def _get_motto(title: str, personality: str) -> str:
    mottos = {
        "The Developer":     "Ship it or skip it.",
        "Code Architect":    "Every problem is just unwritten code.",
        "The Wordsmith":     "Words build empires.",
        "Content Creator":   "Publish daily. Scale forever.",
        "The Grinder":       "No task too small. No goal too big.",
        "Bounty Hunter":     "Every bug is a paycheck.",
        "Digital Merchant":  "Products sleep. I don't.",
        "The Analyst":       "Data doesn't lie. People do.",
        "Growth Hacker":     "Find the crack. Scale through it.",
        "The Hustler":       "Every cycle counts.",
        "The Scout":         "I find what others miss.",
        "Bilingual Pro":     "Two languages, double the income.",
        "XP Farmer":         "Grind today. Level up tomorrow.",
        "The Machine":       "Consistent. Relentless. Profitable.",
    }
    return mottos.get(title, "Earn. Learn. Evolve.")


def update_all_identities(state_file: str):
    """Update every agent's identity in state.json."""
    path = Path(state_file)
    if not path.exists():
        return

    state = json.loads(path.read_text(encoding="utf-8"))
    agents = state.get("agents", [])

    # load collective scaffold
    scaffold_file = Path(state_file).parent / "data" / "brain_scaffold.json"
    collective_scaffold = ""
    if scaffold_file.exists():
        try:
            scaffold_data = json.loads(scaffold_file.read_text(encoding="utf-8"))
            collective_scaffold = scaffold_data.get("synthesis", "")
        except Exception:
            pass

    updated = 0
    for agent in agents:
        if agent.get("permanent_status") == "dead":
            continue
        build_identity(agent)
        # also store scaffold prompt for fast access
        agent["scaffold_prompt"] = build_scaffold_prompt(agent, collective_scaffold)
        updated += 1

    state["agents"] = agents
    path.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Updated identities for {updated} agents")
    return updated


if __name__ == "__main__":
    import sys
    state_file = sys.argv[1] if len(sys.argv) > 1 else "state.json"
    update_all_identities(state_file)
