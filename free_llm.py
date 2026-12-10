"""Free LLM Client — real AI for agents, zero cost.

Providers (all free, no card needed):
  1. Groq          — groq.com, email signup, 14,400 req/day, Llama 3.3 70B
  2. Google Gemini — just your Google account, 1M tokens/day, gemini-1.5-flash
  3. OpenRouter    — openrouter.ai, email signup, free models (:free tier)
  4. HuggingFace   — huggingface.co, email signup, open source models

Secrets to add in GitHub (all free):
  GROQ_API_KEY       — from console.groq.com/keys
  GEMINI_API_KEY     — from aistudio.google.com/app/apikey
  OPENROUTER_API_KEY — from openrouter.ai/keys

Agents call: ask(prompt) — gets a real LLM response, free, automatically.
"""
from __future__ import annotations
import json, os, time, urllib.request, urllib.parse
from pathlib import Path
from typing import Any, Dict, Optional

ROOT = Path(__file__).resolve().parent
LOG  = ROOT / "free_llm_log.jsonl"

def _log(e: Dict) -> None:
    e.setdefault("at", __import__("datetime").datetime.utcnow().isoformat())
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(e, ensure_ascii=False) + "\n")

def _post(url: str, headers: Dict, body: Dict, timeout: int = 30) -> Optional[Dict]:
    payload = json.dumps(body).encode()
    req = urllib.request.Request(url, data=payload, headers={
        "Content-Type": "application/json",
        **headers,
    }, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "ignore"))
    except Exception as ex:
        _log({"action": "http_error", "url": url[:60], "error": str(ex)[:100]})
        return None

# ── OpenAI (ChatGPT) ──────────────────────────────────────────────────────────

def _openai(prompt: str, system: str, max_tokens: int) -> Optional[str]:
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        return None
    data = _post(
        "https://api.openai.com/v1/chat/completions",
        {"Authorization": f"Bearer {key}"},
        {
            "model": "gpt-4o-mini",   # cheapest, most cost-effective
            "messages": [
                {"role": "system", "content": system},
                {"role": "user",   "content": prompt},
            ],
            "max_tokens": max_tokens,
            "temperature": 0.7,
        }
    )
    if data and data.get("choices"):
        _log({"provider": "openai", "ok": True,
               "tokens": data.get("usage", {}).get("total_tokens", 0)})
        return data["choices"][0]["message"]["content"].strip()
    _log({"provider": "openai", "ok": False, "resp": str(data)[:100]})
    return None

# ── Grok (xAI) ────────────────────────────────────────────────────────────────

def _grok(prompt: str, system: str, max_tokens: int) -> Optional[str]:
    key = os.getenv("GROK_API_KEY", "").strip() or os.getenv("XAI_API_KEY", "").strip()
    if not key:
        return None
    data = _post(
        "https://api.x.ai/v1/chat/completions",
        {"Authorization": f"Bearer {key}"},
        {
            "model": "grok-3-mini",
            "messages": [
                {"role": "system", "content": system},
                {"role": "user",   "content": prompt},
            ],
            "max_tokens": max_tokens,
            "temperature": 0.7,
        }
    )
    if data and data.get("choices"):
        _log({"provider": "grok", "ok": True,
               "tokens": data.get("usage", {}).get("total_tokens", 0)})
        return data["choices"][0]["message"]["content"].strip()
    _log({"provider": "grok", "ok": False, "resp": str(data)[:100]})
    return None

# ── Groq ──────────────────────────────────────────────────────────────────────

def _groq(prompt: str, system: str, max_tokens: int) -> Optional[str]:
    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key:
        return None
    data = _post(
        "https://api.groq.com/openai/v1/chat/completions",
        {"Authorization": f"Bearer {key}"},
        {
            "model": "llama-3.3-70b-versatile",
            "messages": [
                {"role": "system", "content": system},
                {"role": "user",   "content": prompt},
            ],
            "max_tokens": max_tokens,
            "temperature": 0.7,
        }
    )
    if data and data.get("choices"):
        _log({"provider": "groq", "ok": True, "tokens": data.get("usage", {}).get("total_tokens", 0)})
        return data["choices"][0]["message"]["content"].strip()
    _log({"provider": "groq", "ok": False, "resp": str(data)[:100]})
    return None

# ── Google Gemini ─────────────────────────────────────────────────────────────

def _gemini(prompt: str, system: str, max_tokens: int) -> Optional[str]:
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        return None
    url  = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={key}"
    data = _post(url, {}, {
        "system_instruction": {"parts": [{"text": system}]},
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0.7},
    })
    if data and data.get("candidates"):
        text = data["candidates"][0].get("content", {}).get("parts", [{}])[0].get("text", "")
        if text:
            _log({"provider": "gemini", "ok": True})
            return text.strip()
    _log({"provider": "gemini", "ok": False, "resp": str(data)[:100]})
    return None

# ── OpenRouter (free models) ──────────────────────────────────────────────────

OPENROUTER_FREE_MODELS = [
    "meta-llama/llama-3.2-3b-instruct:free",
    "google/gemma-3-27b-it:free",
    "mistralai/mistral-7b-instruct:free",
    "microsoft/phi-3-mini-128k-instruct:free",
]

def _openrouter(prompt: str, system: str, max_tokens: int) -> Optional[str]:
    key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not key:
        return None
    for model in OPENROUTER_FREE_MODELS:
        data = _post(
            "https://openrouter.ai/api/v1/chat/completions",
            {
                "Authorization": f"Bearer {key}",
                "HTTP-Referer":  "https://github.com/Skyblue10069/agent-evolution-farm",
                "X-Title":       "Agent Evolution Farm",
            },
            {
                "model": model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user",   "content": prompt},
                ],
                "max_tokens": max_tokens,
            }
        )
        if data and data.get("choices"):
            text = data["choices"][0]["message"]["content"].strip()
            if text:
                _log({"provider": "openrouter", "model": model, "ok": True})
                return text
        time.sleep(1)
    _log({"provider": "openrouter", "ok": False})
    return None

# ── HuggingFace Inference API ─────────────────────────────────────────────────

def _huggingface(prompt: str, max_tokens: int) -> Optional[str]:
    key = os.getenv("HF_API_KEY", "").strip()
    if not key:
        return None
    model = "mistralai/Mistral-7B-Instruct-v0.3"
    url   = f"https://api-inference.huggingface.co/models/{model}"
    data  = _post(url, {"Authorization": f"Bearer {key}"},
                   {"inputs": prompt, "parameters": {"max_new_tokens": max_tokens}})
    if isinstance(data, list) and data:
        text = data[0].get("generated_text", "")
        # strip the input prompt from output
        if text.startswith(prompt):
            text = text[len(prompt):]
        if text.strip():
            _log({"provider": "huggingface", "ok": True})
            return text.strip()
    _log({"provider": "huggingface", "ok": False})
    return None

# ── public API ────────────────────────────────────────────────────────────────

def ask(prompt: str,
        system: str = "You are a helpful, capable AI agent working autonomously to complete tasks and earn money. Be concise and practical.",
        max_tokens: int = 800) -> str:
    """
    Ask the LLM a question. Tries all free providers in order.
    Returns the response text, or empty string if all providers fail.
    """
    # 1. Local Ollama — unlimited, free, runs on GitHub Actions runner
    try:
        from local_llm import ask as local_ask, is_running
        if is_running():
            result = local_ask(prompt, system=system, max_tokens=max_tokens)
            if result:
                _save_state({"provider": "local_ollama", "ok": True})
                return result
    except Exception:
        pass

    # 2. Groq — he has the key, fastest cloud option
    result = _groq(prompt, system, max_tokens)
    if result:
        return result

    # 3. Gemini — he has the key, 1M tokens/day
    result = _gemini(prompt, system, max_tokens)
    if result:
        return result

    # 4. OpenRouter free models — last resort
    result = _openrouter(prompt, system, max_tokens)
    if result:
        return result

    # 3. OpenRouter free models
    result = _openrouter(prompt, system, max_tokens)
    if result:
        return result

    # 4. HuggingFace
    result = _huggingface(prompt, max_tokens)
    if result:
        return result

    _log({"action": "all_providers_failed", "prompt_len": len(prompt)})
    return ""


def ask_json(prompt: str, system: str = None, max_tokens: int = 800) -> Dict:
    """Ask for a JSON response. Returns parsed dict or empty dict."""
    sys_prompt = (system or "") + "\nRespond ONLY with valid JSON. No explanation, no markdown, no backticks."
    response   = ask(prompt, sys_prompt, max_tokens)
    # strip markdown fences if present
    clean = response.strip().lstrip("```json").lstrip("```").rstrip("```").strip()
    try:
        return json.loads(clean)
    except Exception:
        # try to extract JSON object
        m = __import__("re").search(r'\{.*\}', clean, __import__("re").S)
        if m:
            try:
                return json.loads(m.group())
            except Exception:
                pass
    return {}


def status() -> Dict[str, Any]:
    return {
        "grok":        {"ready": bool(os.getenv("GROK_API_KEY") or os.getenv("XAI_API_KEY")), "signup": "x.ai/api",             "free": "$25 free credits"},
        "openai":      {"ready": bool(os.getenv("OPENAI_API_KEY")),     "signup": "platform.openai.com",    "free": "pay per use"},
        "groq":        {"ready": bool(os.getenv("GROQ_API_KEY")),       "signup": "console.groq.com",       "free": "14,400 req/day"},
        "gemini":      {"ready": bool(os.getenv("GEMINI_API_KEY")),     "signup": "aistudio.google.com",    "free": "1M tokens/day"},
        "openrouter":  {"ready": bool(os.getenv("OPENROUTER_API_KEY")), "signup": "openrouter.ai",          "free": "free models"},
        "huggingface": {"ready": bool(os.getenv("HF_API_KEY")),         "signup": "huggingface.co",         "free": "free inference"},
    }


def main() -> None:
    s = status()
    ready = [k for k, v in s.items() if v["ready"]]
    missing = [k for k, v in s.items() if not v["ready"]]
    print(f"FREE_LLM: {len(ready)} provider(s) ready: {ready or 'NONE'}")
    if missing:
        print(f"  Add keys for: {missing}")
        for k in missing:
            print(f"  {k}: {s[k]['signup']} → GitHub secret {k.upper()}_API_KEY")


if __name__ == "__main__":
    main()
