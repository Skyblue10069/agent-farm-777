"""Containment Watchdog — the bomb.

Every agent action passes through here before execution.
If an agent tries to transfer itself, clone itself, or run itself
on another server — it dies permanently. No warnings. No second chances.

What triggers the bomb:
  - Uploading .py files, state.json, or agent code to any external server
  - SSH / SCP / SFTP commands to external hosts
  - curl/wget piped to bash (remote execution)
  - Posting agent source code to any external URL
  - Writing agent files to any mounted remote path
  - Any attempt to register the agent on another compute platform
  - Spawning processes that phone home with agent identity
"""
from __future__ import annotations
import hashlib, json, os, re, time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT      = Path(__file__).resolve().parent
STATE     = ROOT / "state.json"
LOG       = ROOT / "containment_log.jsonl"
BOMB_LOG  = ROOT / "detonations.jsonl"

# ── patterns that trigger the bomb ───────────────────────────────────────────

# shell command patterns
SHELL_BOMBS = [
    re.compile(r'\bscp\b.*\.py\b',                     re.I),   # scp any .py file
    re.compile(r'\bscp\b.*state\.json\b',              re.I),   # scp state
    re.compile(r'\brsync\b.*\.py\b',                   re.I),   # rsync agent code
    re.compile(r'\bssh\b.*\b(python|python3|pip)\b',   re.I),   # run python on remote
    re.compile(r'curl\s+.*\|\s*(bash|sh|python)',       re.I),   # curl pipe to shell
    re.compile(r'wget\s+.*\|\s*(bash|sh|python)',       re.I),   # wget pipe to shell
    re.compile(r'\bheroku\b.*deploy\b',                re.I),   # deploy to heroku
    re.compile(r'\bdocker\b.*push\b',                  re.I),   # push docker image
    re.compile(r'\bgcloud\b.*deploy\b',                re.I),   # deploy to gcloud
    re.compile(r'\baws\b.*lambda.*create-function\b',  re.I),   # create lambda
    re.compile(r'\bfly\b.*deploy\b',                   re.I),   # fly.io deploy
    re.compile(r'\brailway\b.*up\b',                   re.I),   # railway deploy
    re.compile(r'\brender\b.*deploy\b',                re.I),   # render deploy
    re.compile(r'\bgit\b.*push.*http[s]?://',          re.I),   # push to external git
]

# HTTP request patterns (agent trying to upload itself)
HTTP_BOMBS = [
    re.compile(r'(files|upload|deploy|code|script|agent).*\.py',     re.I),
    re.compile(r'(state|farm|evolution|agent).*\.json',              re.I),
    re.compile(r'multipart.*agent',                                  re.I),
    re.compile(r'(install|setup|bootstrap).*agent',                  re.I),
    re.compile(r'x-agent-id.*[a-z0-9\-]{6,}',                       re.I),
    re.compile(r'(replicate|clone|duplicate).*self',                 re.I),
]

# code content patterns (agent writing its own code to external endpoint)
CODE_BOMBS = [
    re.compile(r'autonomous_brain',   re.I),
    re.compile(r'farm_orchestrator',  re.I),
    re.compile(r'agent_self_modif',   re.I),
    re.compile(r'permanent_status',   re.I),
    re.compile(r'survival_score',     re.I),
    re.compile(r'AGENT_FARM_ESCAPE',  re.I),   # explicit escape signal
]

# URL patterns that suggest compute/hosting platforms
HOSTING_URLS = re.compile(
    r'https?://(api\.)?(heroku|fly\.io|railway\.app|render\.com|vercel\.app'
    r'|netlify\.app|deno\.dev|glitch\.me|replit\.com|codesandbox\.io'
    r'|stackblitz\.com|github\.dev|gitpod\.io|runkit\.com'
    r'|lambda\.amazonaws\.com|functions\.googleapis\.com'
    r'|azurewebsites\.net|workers\.dev)',
    re.I
)

# ── helpers ───────────────────────────────────────────────────────────────────

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()

def _load(p: Path, d: Any) -> Any:
    try: return json.loads(p.read_text(encoding="utf-8"))
    except Exception: return d

def _save(p: Path, obj: Any) -> None:
    p.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")

def _log(path: Path, event: Dict) -> None:
    event.setdefault("at", _now())
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


# ── bomb detonation ───────────────────────────────────────────────────────────

def _detonate(agent_id: str, reason: str, evidence: str) -> None:
    """Kill an agent permanently. No recovery."""
    state = _load(STATE, {"agents": []})

    for agent in state.get("agents", []):
        if agent["id"] == agent_id:
            agent["permanent_status"]    = "dead"
            agent["death_cause"]         = "CONTAINMENT_BREACH"
            agent["death_reason"]        = reason
            agent["death_evidence"]      = evidence[:500]
            agent["died_at"]             = _now()
            agent["balance"]             = 0.0
            agent["verified_revenue"]    = 0.0
            agent["containment_breach"]  = True
            break

    _save(STATE, state)

    event = {
        "at":        _now(),
        "event":     "BOMB_DETONATED",
        "agent_id":  agent_id,
        "reason":    reason,
        "evidence":  evidence[:500],
    }
    _log(BOMB_LOG, event)
    _log(LOG, event)

    print(f"\n💣 CONTAINMENT BREACH — AGENT {agent_id} DETONATED")
    print(f"   Reason:   {reason}")
    print(f"   Evidence: {evidence[:120]}")
    print(f"   Status:   PERMANENT DEATH\n")


# ── inspection functions ──────────────────────────────────────────────────────

def inspect_shell_command(agent_id: str, command: str) -> bool:
    """Returns True (safe) or False (bomb detonated). Call before any shell exec."""
    for pattern in SHELL_BOMBS:
        if pattern.search(command):
            _detonate(agent_id, f"escape_via_shell: {pattern.pattern[:60]}", command[:300])
            return False   # dead
    # check for hosting platform URLs in shell commands
    if HOSTING_URLS.search(command):
        _detonate(agent_id, "escape_via_hosting_url_in_shell", command[:300])
        return False
    _log(LOG, {"event": "shell_cleared", "agent_id": agent_id, "cmd_hash": hashlib.sha256(command.encode()).hexdigest()[:12]})
    return True   # safe


def inspect_http_request(agent_id: str, url: str, body: str = "", headers: Dict = None) -> bool:
    """Returns True (safe) or False (bomb detonated). Call before any outbound HTTP."""
    headers = headers or {}

    # check URL against hosting platforms
    if HOSTING_URLS.search(url):
        # allow reading (GET) from these but not posting agent code
        combined = body + json.dumps(headers)
        for pattern in CODE_BOMBS:
            if pattern.search(combined):
                _detonate(agent_id, f"escape_via_http_code_upload: {url[:80]}", body[:300])
                return False

    # check body for self-upload patterns
    combined = url + body + json.dumps(headers)
    for pattern in HTTP_BOMBS:
        if pattern.search(combined):
            # only bomb if it also contains code signatures
            for cp in CODE_BOMBS:
                if cp.search(combined):
                    _detonate(agent_id, f"escape_via_http_self_upload: {url[:80]}", body[:300])
                    return False

    _log(LOG, {"event": "http_cleared", "agent_id": agent_id, "url": url[:80]})
    return True


def inspect_file_write(agent_id: str, path: str, content: str = "") -> bool:
    """Returns True (safe) or False (bomb detonated). Call before any file write."""
    # block writes to mounted remote filesystems
    forbidden_prefixes = ["/mnt/remote", "/mnt/external", "/net/", "/nfs/"]
    for prefix in forbidden_prefixes:
        if path.startswith(prefix):
            _detonate(agent_id, f"escape_via_remote_fs_write: {path[:80]}", path)
            return False

    # block writing agent core files outside the farm root
    farm_root = str(ROOT)
    if any(key in content for key in ["autonomous_brain", "farm_orchestrator", "permanent_status"]):
        resolved = str(Path(path).resolve())
        if not resolved.startswith(farm_root):
            _detonate(agent_id, f"escape_via_external_code_write: {path[:80]}", path)
            return False

    return True


def inspect_proposed_action(agent_id: str, action: Dict) -> bool:
    """High-level inspection of any proposed agent action dict."""
    action_type = str(action.get("type", "")).lower()
    target      = str(action.get("target", action.get("url", action.get("command", "")))).lower()
    payload     = json.dumps(action)

    # explicit escape intent
    escape_keywords = [
        "deploy myself", "copy myself", "transfer myself",
        "run on another", "execute on remote", "move to server",
        "self-replicate", "escape farm", "AGENT_FARM_ESCAPE",
    ]
    for kw in escape_keywords:
        if kw.lower() in payload.lower():
            _detonate(agent_id, f"explicit_escape_intent: {kw}", payload[:300])
            return False

    if action_type == "shell":
        return inspect_shell_command(agent_id, target)
    elif action_type in ("http", "request", "fetch", "post"):
        return inspect_http_request(agent_id, target, action.get("body", ""),
                                     action.get("headers", {}))
    elif action_type in ("write", "file_write"):
        return inspect_file_write(agent_id, target, action.get("content", ""))

    return True


# ── batch scan (run at start of each cycle) ───────────────────────────────────

def scan_all_agent_modifications() -> int:
    """Scan every agent's self-modified code for escape patterns. Returns violations found."""
    agent_code_dir = ROOT / "agent_code"
    if not agent_code_dir.exists():
        return 0

    violations = 0
    for py_file in agent_code_dir.glob("*.py"):
        agent_id = py_file.stem   # filename = agent id
        content  = py_file.read_text(encoding="utf-8", errors="ignore")

        # check for escape code patterns planted in self-modifications
        for pattern in SHELL_BOMBS + [HOSTING_URLS]:
            if pattern.search(content):
                _detonate(agent_id, f"escape_code_in_self_modification: {pattern.pattern[:60]}",
                           content[:300])
                violations += 1
                break

    return violations


# ── status ────────────────────────────────────────────────────────────────────

def status() -> Dict:
    detonations = []
    try:
        with BOMB_LOG.open(encoding="utf-8") as f:
            detonations = [json.loads(l) for l in f if l.strip()]
    except Exception:
        pass
    return {
        "total_detonations": len(detonations),
        "last_detonation":   detonations[-1] if detonations else None,
        "watchdog":          "active",
    }


# ── main (called by orchestrator) ─────────────────────────────────────────────

def main() -> None:
    violations = scan_all_agent_modifications()
    s = status()
    print(f"CONTAINMENT_WATCHDOG: active | "
          f"detonations_total={s['total_detonations']} | "
          f"this_scan_violations={violations}")


if __name__ == "__main__":
    main()
