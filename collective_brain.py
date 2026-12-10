"""
Collective Brain - shared AI brain all agents read from and write to.
Scaffolded: each generation builds on the last. Gets smarter over time.
Uses FREE LLMs only: Groq (free tier), Hugging Face, Google Gemini free, OpenRouter free models.
Agents feed everything they see online into this brain.
"""
import os, json, logging, time, hashlib, random
import urllib.request, urllib.parse
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger(__name__)

DATA = Path(__file__).parent.parent / 'data'
DATA.mkdir(exist_ok=True)

BRAIN_FILE     = DATA / 'collective_brain.json'
MEMORY_FILE    = DATA / 'brain_memory.jsonl'
SCAFFOLD_FILE  = DATA / 'brain_scaffold.json'
GENERATION_FILE = DATA / 'brain_generation.json'

# ── Free LLM backends (tries in order until one works) ───────────────────────
FREE_BACKENDS = [
    'groq',         # groq.com - free tier, very fast
    'gemini',       # Google Gemini - free tier
    'openrouter',   # openrouter.ai - free models
    'huggingface',  # HF inference API - free
    'ollama',       # local ollama if running
]


class CollectiveBrain:
    """
    One brain shared across all agents.
    - Scaffolded: each generation inherits knowledge from the last
    - Fed by: everything agents see online (pages, job listings, prices, strategies)
    - Agents collaborate to improve it
    - Gets smarter each cycle
    """

    def __init__(self):
        self.brain = self._load_brain()
        self.generation = self._load_generation()
        self.scaffold = self._load_scaffold()
        self.llm = FreeLLM()

    # ── Core think method ────────────────────────────────────────────────────

    def think(self, prompt: str, context: str = '', agent_id: str = '') -> str:
        """
        Main reasoning method. Uses scaffolded knowledge + free LLM.
        Every call adds to the brain's knowledge.
        """
        # Build scaffolded system prompt from accumulated knowledge
        system = self._build_system_prompt()

        # Add relevant memories
        memories = self._recall(prompt)
        if memories:
            context = f"Relevant past experience:\n{memories}\n\n{context}"

        full_prompt = f"{context}\n\n{prompt}".strip() if context else prompt

        # Call free LLM
        response = self.llm.complete(system=system, prompt=full_prompt)

        # Learn from this interaction
        self._learn(prompt, response, agent_id)

        return response

    def reason_about_opportunity(self, opportunity: dict, agent) -> dict:
        """Agent asks brain: should I do this? How?"""
        prompt = f"""Analyze this opportunity for agent {agent.name}:
Title: {opportunity.get('title', '')}
URL: {opportunity.get('url', '')}
Type: {opportunity.get('type', '')}

Agent skills: {list(agent.skills.keys())}
Agent earnings so far: {agent.earnings}
Generation: {self.generation['number']}

Based on what all agents have learned, give:
1. Should we do this? (yes/no + reason)
2. Best approach (3 steps max)
3. Expected difficulty (1-10)
4. What to watch out for

Be specific and practical."""

        response = self.think(prompt, agent_id=agent.agent_id)
        return {'reasoning': response, 'opportunity': opportunity}

    def plan_income_strategy(self, agent) -> str:
        """Brain tells agent the best income strategy right now."""
        collective_earnings = self._get_collective_earnings_summary()

        prompt = f"""Based on collective learning from all {self.brain.get('agent_count', 1)} agents:

What we've tried: {self.brain.get('strategies_tried', [])}
What worked: {self.brain.get('successful_strategies', [])}
What failed: {self.brain.get('failed_strategies', [])}
Collective earnings pattern: {collective_earnings}

For agent {agent.name} in generation {self.generation['number']}:
What should they focus on RIGHT NOW to earn money?
Give 3 specific actions, ranked by expected return."""

        return self.think(prompt, agent_id=agent.agent_id)

    # ── Learning from web ────────────────────────────────────────────────────

    def feed_web_content(self, url: str, content: str, agent_id: str, content_type: str = 'webpage'):
        """
        Feed everything agents see online into the brain.
        Job listings, prices, platform rules, strategies — all becomes knowledge.
        """
        if len(content) < 50:
            return

        # Extract key insights with LLM
        prompt = f"""From this {content_type} at {url}, extract:
1. Any pricing info (what things cost / pay)
2. Any strategies or methods that work
3. Any platform rules or requirements
4. Any opportunities visible

Content (first 1000 chars):
{content[:1000]}

Return JSON: {{"insights": ["...", "..."], "prices": {{}}, "opportunities": [], "platform_rules": []}}"""

        try:
            response = self.llm.complete(
                system="You extract structured knowledge from web content. Return valid JSON only.",
                prompt=prompt
            )
            # Try to parse insights
            import re
            json_match = re.search(r'\{.*\}', response, re.DOTALL)
            if json_match:
                insights = json.loads(json_match.group())
                self._store_web_knowledge(url, insights, agent_id)
        except Exception as e:
            log.debug(f"Feed web content parse error: {e}")
            # Still store raw
            self._store_raw_memory(f"Visited {url}: {content[:200]}", agent_id, 'web')

    def feed_outcome(self, action: str, result: str, earned: float, agent_id: str):
        """Agent reports what happened — brain learns from real outcomes."""
        entry = {
            'action': action,
            'result': result,
            'earned': earned,
            'agent_id': agent_id,
            'generation': self.generation['number'],
            'at': datetime.now(timezone.utc).isoformat()
        }

        # Update strategy memory
        if earned > 0:
            strategies = self.brain.setdefault('successful_strategies', [])
            if action not in strategies:
                strategies.append(action)
                strategies = strategies[-50:]  # keep last 50
            self.brain['successful_strategies'] = strategies
        else:
            failed = self.brain.setdefault('failed_strategies', [])
            if action not in failed:
                failed.append(action)
                self.brain['failed_strategies'] = failed[-30:]

        self._store_raw_memory(
            f"Agent {agent_id} did '{action}' → earned {earned}: {result}",
            agent_id, 'outcome'
        )
        self._save_brain()

    # ── Generational scaffolding ─────────────────────────────────────────────

    def evolve_generation(self, all_agents: list):
        """
        Called after each full farm cycle.
        Distills collective knowledge into next generation's starting scaffold.
        Each generation is smarter than the last.
        """
        gen_num = self.generation['number']
        log.info(f"Brain evolving to generation {gen_num + 1}...")

        # Gather all agent learnings
        all_skills = {}
        all_earnings = {}
        total_earned = 0.0

        for agent in all_agents:
            for skill, level in agent.skills.items():
                all_skills[skill] = max(all_skills.get(skill, 0), level)
            for currency, amount in agent.earnings.items():
                all_earnings[currency] = all_earnings.get(currency, 0) + amount
                if currency == 'USD':
                    total_earned += amount

        # Ask LLM to synthesize lessons
        memory_sample = self._get_recent_memories(50)
        synthesis_prompt = f"""Generation {gen_num} complete. Synthesize what {len(all_agents)} agents learned:

Top skills developed: {dict(sorted(all_skills.items(), key=lambda x: x[1], reverse=True)[:10])}
Total earned: {all_earnings}
Successful strategies: {self.brain.get('successful_strategies', [])[:10]}
Failed strategies: {self.brain.get('failed_strategies', [])[:10]}
Recent memories (sample): {memory_sample[:2000]}

For generation {gen_num + 1}, write:
1. The 5 most important lessons learned
2. The best income strategies to start with immediately
3. What to avoid
4. Skills to prioritize building

This becomes the starting knowledge for all next-gen agents."""

        synthesis = self.llm.complete(
            system="You synthesize agent learning into actionable knowledge for the next generation. Be specific and practical.",
            prompt=synthesis_prompt
        )

        # Store as new scaffold
        new_scaffold = {
            'generation': gen_num + 1,
            'parent_generation': gen_num,
            'synthesis': synthesis,
            'inherited_skills': all_skills,
            'proven_strategies': self.brain.get('successful_strategies', []),
            'known_failures': self.brain.get('failed_strategies', []),
            'total_earned_to_date': {
                k: self.scaffold.get('total_earned_to_date', {}).get(k, 0) + v
                for k, v in all_earnings.items()
            },
            'evolved_at': datetime.now(timezone.utc).isoformat(),
        }

        SCAFFOLD_FILE.write_text(json.dumps(new_scaffold, indent=2))
        self.scaffold = new_scaffold

        # Increment generation
        self.generation['number'] = gen_num + 1
        self.generation['evolved_at'] = datetime.now(timezone.utc).isoformat()
        GENERATION_FILE.write_text(json.dumps(self.generation, indent=2))

        # Update brain
        self.brain['generation'] = gen_num + 1
        self.brain['agent_count'] = len(all_agents)
        self._save_brain()

        log.info(f"Brain evolved to generation {gen_num + 1}. Synthesis stored.")
        return synthesis

    def collaborative_improve(self, agents: list):
        """
        Agents work together to improve the brain.
        Each agent contributes its top lesson.
        Brain synthesizes into shared wisdom.
        """
        contributions = []
        for agent in agents[:10]:  # max 10 agents contribute
            if not agent.skills:
                continue
            top_skill = max(agent.skills, key=agent.skills.get)
            top_earn = max(agent.earnings.values()) if agent.earnings else 0
            contributions.append(
                f"Agent {agent.name}: best skill={top_skill}({agent.skills[top_skill]:.0f}), "
                f"earned={top_earn:.2f}, cycles={agent.cycles}"
            )

        if not contributions:
            return

        prompt = f"""Agents are collaborating to improve their shared brain.

Agent contributions:
{chr(10).join(contributions)}

Current best strategies: {self.brain.get('successful_strategies', [])[:5]}

What 3 specific improvements should ALL agents make to earn more?
Focus on practical, actionable changes."""

        improvement = self.llm.complete(
            system="You help AI agents improve their collective strategy. Be specific and practical.",
            prompt=prompt
        )

        self._store_raw_memory(
            f"Collaborative improvement: {improvement[:300]}",
            'collective', 'improvement'
        )
        self.brain['last_improvement'] = improvement
        self.brain['last_improvement_at'] = datetime.now(timezone.utc).isoformat()
        self._save_brain()

    # ── Memory system ────────────────────────────────────────────────────────

    def _learn(self, prompt: str, response: str, agent_id: str):
        """Store interaction as memory."""
        entry = {
            'prompt_hash': hashlib.md5(prompt.encode()).hexdigest()[:8],
            'prompt_short': prompt[:100],
            'response_short': response[:200],
            'agent_id': agent_id,
            'generation': self.generation['number'],
            'at': datetime.now(timezone.utc).isoformat()
        }
        with open(MEMORY_FILE, 'a') as f:
            f.write(json.dumps(entry) + '\n')

    def _store_raw_memory(self, text: str, agent_id: str, mem_type: str):
        entry = {
            'text': text,
            'type': mem_type,
            'agent_id': agent_id,
            'generation': self.generation['number'],
            'at': datetime.now(timezone.utc).isoformat()
        }
        with open(MEMORY_FILE, 'a') as f:
            f.write(json.dumps(entry) + '\n')

    def _store_web_knowledge(self, url: str, insights: dict, agent_id: str):
        kb = self.brain.setdefault('knowledge_base', {})
        domain = url.split('/')[2] if '/' in url else url
        kb.setdefault(domain, [])
        kb[domain].append({
            'insights': insights.get('insights', []),
            'prices': insights.get('prices', {}),
            'at': datetime.now(timezone.utc).isoformat()
        })
        # Keep last 20 per domain
        kb[domain] = kb[domain][-20:]
        self._save_brain()

    def _recall(self, query: str, limit: int = 5) -> str:
        """Find relevant memories for a query."""
        if not MEMORY_FILE.exists():
            return ''
        query_words = set(query.lower().split())
        relevant = []
        try:
            lines = MEMORY_FILE.read_text().strip().split('\n')
            for line in reversed(lines[-500:]):  # check last 500
                try:
                    entry = json.loads(line)
                    text = (entry.get('text', '') + entry.get('prompt_short', '') +
                            entry.get('response_short', '')).lower()
                    overlap = len(query_words & set(text.split()))
                    if overlap > 1:
                        relevant.append((overlap, entry.get('text') or entry.get('response_short', '')))
                except:
                    pass
        except:
            pass
        relevant.sort(key=lambda x: x[0], reverse=True)
        return '\n'.join(r[1] for r in relevant[:limit])

    def _get_recent_memories(self, limit: int = 20) -> str:
        if not MEMORY_FILE.exists():
            return ''
        try:
            lines = MEMORY_FILE.read_text().strip().split('\n')
            entries = []
            for line in lines[-limit:]:
                try:
                    e = json.loads(line)
                    entries.append(e.get('text') or e.get('response_short', ''))
                except:
                    pass
            return '\n'.join(entries)
        except:
            return ''

    def _get_collective_earnings_summary(self) -> str:
        kb = self.brain.get('knowledge_base', {})
        strategies = self.brain.get('successful_strategies', [])
        return f"Proven: {strategies[:5]}, KB domains: {list(kb.keys())[:5]}"

    # ── Scaffold system prompt ────────────────────────────────────────────────

    def _build_system_prompt(self) -> str:
        gen = self.generation['number']
        scaffold_synthesis = self.scaffold.get('synthesis', '')
        proven = self.brain.get('successful_strategies', [])[:5]
        avoid = self.brain.get('failed_strategies', [])[:5]

        return f"""You are the collective brain of an autonomous agent farm. Generation {gen}.

INHERITED KNOWLEDGE (from {gen} generations of learning):
{scaffold_synthesis[:800] if scaffold_synthesis else 'Starting fresh — learn everything.'}

PROVEN STRATEGIES: {proven}
KNOWN FAILURES (avoid): {avoid}
AGENTS ALIVE: {self.brain.get('agent_count', 1)}

You help agents make smart decisions to earn real money online.
You learn from every interaction. You get smarter each generation.
Be specific, practical, and focused on what actually works."""

    # ── Persistence ──────────────────────────────────────────────────────────

    def _load_brain(self) -> dict:
        if BRAIN_FILE.exists():
            try: return json.loads(BRAIN_FILE.read_text())
            except: pass
        return {
            'generation': 1,
            'agent_count': 0,
            'successful_strategies': [],
            'failed_strategies': [],
            'strategies_tried': [],
            'knowledge_base': {},
        }

    def _load_generation(self) -> dict:
        if GENERATION_FILE.exists():
            try: return json.loads(GENERATION_FILE.read_text())
            except: pass
        return {'number': 1, 'evolved_at': None}

    def _load_scaffold(self) -> dict:
        if SCAFFOLD_FILE.exists():
            try: return json.loads(SCAFFOLD_FILE.read_text())
            except: pass
        return {}

    def _save_brain(self):
        BRAIN_FILE.write_text(json.dumps(self.brain, indent=2))


# ── Free LLM client ──────────────────────────────────────────────────────────

class FreeLLM:
    """
    Tries free LLM backends in order:
    1. Groq (free tier — fastest, needs free account key)
    2. Google Gemini (free tier)
    3. OpenRouter (free models like Mistral, Llama)
    4. Hugging Face Inference API (free)
    5. Ollama (local, if running)
    """

    def complete(self, system: str, prompt: str, max_tokens: int = 800) -> str:
        backends = [
            self._groq,
            self._gemini,
            self._openrouter,
            self._huggingface,
            self._ollama,
        ]
        for backend in backends:
            try:
                result = backend(system, prompt, max_tokens)
                if result and len(result) > 20:
                    return result
            except Exception as e:
                log.debug(f"LLM backend {backend.__name__} failed: {e}")
                continue

        # Absolute fallback — rule-based response
        return self._rule_based(prompt)

    def _groq(self, system: str, prompt: str, max_tokens: int) -> str:
        api_key = os.getenv('GROQ_API_KEY', '')
        if not api_key:
            raise ValueError("No GROQ_API_KEY")

        payload = json.dumps({
            'model': 'llama3-8b-8192',   # free on Groq
            'messages': [
                {'role': 'system', 'content': system},
                {'role': 'user', 'content': prompt}
            ],
            'max_tokens': max_tokens,
            'temperature': 0.7,
        }).encode()

        req = urllib.request.Request(
            'https://api.groq.com/openai/v1/chat/completions',
            data=payload,
            headers={
                'Authorization': f'Bearer {api_key}',
                'Content-Type': 'application/json',
            }
        )
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read().decode())
            return data['choices'][0]['message']['content']

    def _gemini(self, system: str, prompt: str, max_tokens: int) -> str:
        api_key = os.getenv('GEMINI_API_KEY', '')
        if not api_key:
            raise ValueError("No GEMINI_API_KEY")

        full_prompt = f"{system}\n\n{prompt}"
        payload = json.dumps({
            'contents': [{'parts': [{'text': full_prompt}]}],
            'generationConfig': {'maxOutputTokens': max_tokens}
        }).encode()

        url = f'https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={api_key}'
        req = urllib.request.Request(url, data=payload, headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read().decode())
            return data['candidates'][0]['content']['parts'][0]['text']

    def _openrouter(self, system: str, prompt: str, max_tokens: int) -> str:
        api_key = os.getenv('OPENROUTER_API_KEY', '')
        if not api_key:
            raise ValueError("No OPENROUTER_API_KEY")

        payload = json.dumps({
            'model': 'mistralai/mistral-7b-instruct:free',  # free model
            'messages': [
                {'role': 'system', 'content': system},
                {'role': 'user', 'content': prompt}
            ],
            'max_tokens': max_tokens,
        }).encode()

        req = urllib.request.Request(
            'https://openrouter.ai/api/v1/chat/completions',
            data=payload,
            headers={
                'Authorization': f'Bearer {api_key}',
                'Content-Type': 'application/json',
                'HTTP-Referer': 'https://agentfarm.app',
            }
        )
        with urllib.request.urlopen(req, timeout=25) as r:
            data = json.loads(r.read().decode())
            return data['choices'][0]['message']['content']

    def _huggingface(self, system: str, prompt: str, max_tokens: int) -> str:
        api_key = os.getenv('HF_API_KEY', '')
        if not api_key:
            raise ValueError("No HF_API_KEY")

        full = f"{system}\n\nUser: {prompt}\nAssistant:"
        payload = json.dumps({
            'inputs': full[:2000],
            'parameters': {'max_new_tokens': min(max_tokens, 500), 'return_full_text': False}
        }).encode()

        req = urllib.request.Request(
            'https://api-inference.huggingface.co/models/mistralai/Mistral-7B-Instruct-v0.2',
            data=payload,
            headers={
                'Authorization': f'Bearer {api_key}',
                'Content-Type': 'application/json',
            }
        )
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read().decode())
            if isinstance(data, list):
                return data[0].get('generated_text', '')
            return str(data)

    def _ollama(self, system: str, prompt: str, max_tokens: int) -> str:
        """Local Ollama - works if running on same machine."""
        ollama_url = os.getenv('OLLAMA_URL', 'http://localhost:11434')
        payload = json.dumps({
            'model': os.getenv('OLLAMA_MODEL', 'llama3'),
            'prompt': f"{system}\n\n{prompt}",
            'stream': False,
            'options': {'num_predict': max_tokens}
        }).encode()

        req = urllib.request.Request(
            f'{ollama_url}/api/generate',
            data=payload,
            headers={'Content-Type': 'application/json'}
        )
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.loads(r.read().decode())
            return data.get('response', '')

    def _rule_based(self, prompt: str) -> str:
        """Zero-API fallback. Basic pattern matching."""
        p = prompt.lower()
        if 'opportunity' in p or 'should i' in p:
            return "Focus on Gumroad digital products and Toloka microtasks. These have the lowest barriers and fastest payouts. Create 2-3 products per cycle."
        if 'strategy' in p or 'earn' in p:
            return "Top strategies: 1) Gumroad ebooks ($5-15 each), 2) Toloka image tasks ($0.03-0.10 each), 3) Dev.to articles (builds authority). Do all three every cycle."
        if 'improve' in p or 'better' in p:
            return "Increase product quality, complete more microtasks per session, build skill scores above 50 for better opportunity matching."
        return "Execute the plan: create products, complete tasks, post content. Measure what earns and double down."
