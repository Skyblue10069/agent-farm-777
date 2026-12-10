"""Local LLM — runs a real AI model directly on the GitHub Actions runner.

Zero API calls. Zero cost. Zero limits. Zero keys needed.
Uses Ollama to run Llama 3.2 3B or Phi-3 mini locally on GitHub's free servers.

The model runs on GitHub's machine — unlimited calls per cycle.
"""
from __future__ import annotations
import json, os, subprocess, time, urllib.request
from pathlib import Path
from typing import Optional

OLLAMA_URL   = "http://localhost:11434"
# Models ranked by quality vs memory (GitHub runners have 7GB RAM)
MODELS = [
    "llama3.2:3b",       # 2.0GB — best quality for the size
    "phi3:mini",         # 2.3GB — Microsoft, surprisingly smart
    "gemma2:2b",         # 1.6GB — Google, fast
    "tinyllama:latest",  # 0.6GB — tiny but works
]

LOG = Path(__file__).resolve().parent / "local_llm_log.jsonl"

def _log(e: dict) -> None:
    e.setdefault("at", __import__("datetime").datetime.utcnow().isoformat())
    with LOG.open("a") as f:
        f.write(json.dumps(e) + "\n")

# ── check if Ollama is running ────────────────────────────────────────────────

def is_running() -> bool:
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=3) as r:
            return r.status == 200
    except Exception:
        return False

# ── get the best available model ─────────────────────────────────────────────

def get_model() -> Optional[str]:
    """Return the best model that's already pulled."""
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=5) as r:
            data = json.loads(r.read().decode())
        pulled = [m["name"] for m in data.get("models", [])]
        for preferred in MODELS:
            if any(preferred.split(":")[0] in p for p in pulled):
                return preferred
        return pulled[0] if pulled else None
    except Exception:
        return None

# ── start Ollama (called by survival.yml but also here as fallback) ───────────

def ensure_running(timeout: int = 120) -> bool:
    if is_running():
        return True
    # try to start it
    try:
        subprocess.Popen(
            ["ollama", "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(timeout // 2):
            time.sleep(2)
            if is_running():
                return True
    except FileNotFoundError:
        _log({"action": "ollama_not_installed"})
    return False

# ── pull a model if none available ───────────────────────────────────────────

def ensure_model() -> Optional[str]:
    model = get_model()
    if model:
        return model
    # pull smallest model that fits in memory
    for m in reversed(MODELS):   # start with smallest
        try:
            print(f"Pulling {m}...")
            result = subprocess.run(
                ["ollama", "pull", m],
                timeout=300, capture_output=True, text=True
            )
            if result.returncode == 0:
                _log({"action": "model_pulled", "model": m})
                return m
        except Exception as ex:
            _log({"action": "pull_error", "model": m, "error": str(ex)[:80]})
    return None

# ── ask ───────────────────────────────────────────────────────────────────────

def ask(prompt: str, system: str = "", max_tokens: int = 800,
         model: str = None) -> str:
    if not is_running():
        if not ensure_running():
            return ""
    if not model:
        model = get_model() or ensure_model()
    if not model:
        return ""

    payload = json.dumps({
        "model":  model,
        "prompt": f"<|system|>\n{system}\n<|user|>\n{prompt}\n<|assistant|>" if system else prompt,
        "stream": False,
        "options": {
            "num_predict": max_tokens,
            "temperature": 0.7,
            "top_p": 0.9,
        }
    }).encode()

    try:
        req = urllib.request.Request(
            f"{OLLAMA_URL}/api/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=120) as r:
            data = json.loads(r.read().decode())
        result = data.get("response", "").strip()
        _log({"action": "ask", "model": model, "ok": bool(result),
               "tokens": data.get("eval_count", 0)})
        return result
    except Exception as ex:
        _log({"action": "ask_error", "error": str(ex)[:100]})
        return ""

def ask_json(prompt: str, system: str = "", max_tokens: int = 600) -> dict:
    sys_prompt = (system or "") + "\nRespond ONLY with valid JSON. No markdown, no explanation."
    response   = ask(prompt, sys_prompt, max_tokens)
    clean = response.strip().lstrip("```json").lstrip("```").rstrip("```").strip()
    try:
        return json.loads(clean)
    except Exception:
        import re
        m = re.search(r'\{.*\}', clean, re.S)
        if m:
            try: return json.loads(m.group())
            except Exception: pass
        m = re.search(r'\[.*\]', clean, re.S)
        if m:
            try: return json.loads(m.group())
            except Exception: pass
    return {}

def status() -> dict:
    running = is_running()
    model   = get_model() if running else None
    return {
        "running": running,
        "model":   model,
        "unlimited": True,
        "cost":    "free",
    }

def main() -> None:
    s = status()
    if s["running"]:
        print(f"LOCAL_LLM: running | model={s['model']} | unlimited=True")
    else:
        print("LOCAL_LLM: Ollama not running — will start on next cycle")
        print("  Ollama is installed via survival.yml automatically")

if __name__ == "__main__":
    main()
