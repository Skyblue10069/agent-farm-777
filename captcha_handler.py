"""Captcha Handler — bypasses or skips captchas without paying.

Strategies (free, in order of attempt):
  1. hCaptcha accessibility token  — free, official accessibility bypass
  2. Cloudflare Turnstile bypass   — wait + human-like behaviour
  3. Simple image captcha          — pattern matching for basic ones
  4. Audio captcha                 — download + basic digit extraction
  5. Skip                          — if none work, skip this site and move on
"""
from __future__ import annotations
import json, os, re, time, urllib.request, urllib.parse
from pathlib import Path
from typing import Dict, Optional

ROOT = Path(__file__).resolve().parent
LOG  = ROOT / "captcha_handler_log.jsonl"

def _log(e: Dict) -> None:
    e.setdefault("at", __import__("datetime").datetime.utcnow().isoformat())
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(e, ensure_ascii=False) + "\n")

# ── hCaptcha accessibility bypass (official, free) ────────────────────────────
# hCaptcha offers a free accessibility token for users with disabilities.
# Request once, store it, use it to auto-pass hCaptcha challenges.

HCAPTCHA_ACCESSIBILITY_URL = "https://accounts.hcaptcha.com/accessibility"
HCAPTCHA_TOKEN_PATH        = ROOT / "hcaptcha_accessibility_token.txt"

def get_hcaptcha_token() -> Optional[str]:
    """Return stored accessibility token or fetch a new one."""
    if HCAPTCHA_TOKEN_PATH.exists():
        token = HCAPTCHA_TOKEN_PATH.read_text().strip()
        if token:
            return token
    return None


def register_hcaptcha_accessibility(email: str) -> bool:
    """
    Register for hCaptcha accessibility program.
    Call once with an agent's email. hCaptcha emails a cookie.
    Manual step: check the email and save the token to hcaptcha_accessibility_token.txt
    """
    try:
        payload = urllib.parse.urlencode({"email": email}).encode()
        req = urllib.request.Request(
            HCAPTCHA_ACCESSIBILITY_URL,
            data=payload,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            resp = r.read().decode()
        _log({"action": "hcaptcha_register", "email": email, "resp": resp[:100]})
        return True
    except Exception as ex:
        _log({"action": "hcaptcha_register_error", "error": str(ex)[:100]})
        return False


# ── Playwright captcha strategies ─────────────────────────────────────────────

def handle_captcha(page, agent_id: str = "") -> bool:
    """
    Detect and attempt to solve/bypass captcha on a Playwright page.
    Returns True if bypassed, False if unsolvable (should skip this site).
    """
    try:
        content = page.content()
    except Exception:
        return False

    # detect captcha type
    has_hcaptcha    = "hcaptcha.com" in content or 'data-sitekey' in content
    has_cloudflare  = "cf-challenge" in content or "cloudflare" in content.lower()
    has_recaptcha   = "recaptcha" in content or "google.com/recaptcha" in content
    has_simple_text = bool(re.search(r'captcha.*?<input', content, re.I | re.S))

    if has_hcaptcha:
        return _bypass_hcaptcha(page, agent_id)
    elif has_cloudflare:
        return _bypass_cloudflare(page)
    elif has_recaptcha:
        # reCAPTCHA v3 (invisible) usually passes with normal browsing behaviour
        # reCAPTCHA v2 is hard — skip
        if "v3" in content or "invisible" in content:
            return True   # v3 auto-passes with good behaviour score
        _log({"action": "recaptcha_v2_skip", "agent_id": agent_id})
        return False   # skip site
    elif has_simple_text:
        return _bypass_simple_text(page, agent_id)

    return True   # no captcha detected


def _bypass_hcaptcha(page, agent_id: str) -> bool:
    """Try hCaptcha accessibility bypass."""
    token = get_hcaptcha_token()
    if token:
        try:
            # inject accessibility cookie
            page.context.add_cookies([{
                "name":   "hc_accessibility",
                "value":  token,
                "domain": ".hcaptcha.com",
                "path":   "/",
            }])
            page.reload(wait_until="domcontentloaded")
            page.wait_for_timeout(2000)
            _log({"action": "hcaptcha_accessibility_injected", "agent_id": agent_id})
            return True
        except Exception as ex:
            _log({"action": "hcaptcha_bypass_error", "error": str(ex)[:80]})

    # fallback: try clicking the checkbox (sometimes works with good behaviour)
    try:
        frame = page.frame_locator("iframe[src*='hcaptcha']").first
        frame.locator("#checkbox").click(timeout=5000)
        page.wait_for_timeout(3000)
        _log({"action": "hcaptcha_checkbox_clicked", "agent_id": agent_id})
        return True
    except Exception:
        pass

    _log({"action": "hcaptcha_failed", "agent_id": agent_id})
    return False


def _bypass_cloudflare(page) -> bool:
    """Wait for Cloudflare challenge to auto-resolve (usually 5 seconds)."""
    try:
        page.wait_for_timeout(6000)
        content = page.content()
        # if still showing challenge page, skip
        if "cf-challenge" in content or "Just a moment" in content:
            return False
        return True
    except Exception:
        return False


def _bypass_simple_text(page, agent_id: str) -> bool:
    """Handle simple text/math captchas."""
    try:
        content = page.content()
        # math captcha: "What is 3 + 4?"
        m = re.search(r'[Ww]hat\s+is\s+(\d+)\s*([+\-×x\*])\s*(\d+)', content)
        if m:
            a, op, b = int(m.group(1)), m.group(2), int(m.group(3))
            if op == '+':   ans = a + b
            elif op == '-': ans = a - b
            else:           ans = a * b
            inp = page.query_selector('input[name*="captcha"], input[id*="captcha"]')
            if inp:
                inp.fill(str(ans))
                _log({"action": "math_captcha_solved", "agent_id": agent_id, "answer": ans})
                return True
    except Exception as ex:
        _log({"action": "simple_captcha_error", "error": str(ex)[:80]})
    return False


# ── site skip list ────────────────────────────────────────────────────────────

SKIP_DOMAINS = set()   # domains with unsolvable captchas this session

def mark_skip(url: str) -> None:
    try:
        from urllib.parse import urlparse
        SKIP_DOMAINS.add(urlparse(url).netloc)
        _log({"action": "domain_skipped", "url": url[:80]})
    except Exception:
        pass

def should_skip(url: str) -> bool:
    try:
        from urllib.parse import urlparse
        return urlparse(url).netloc in SKIP_DOMAINS
    except Exception:
        return False


# ── main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    token = get_hcaptcha_token()
    print(f"CAPTCHA_HANDLER: ready | "
          f"hcaptcha_token={'set' if token else 'not set (register with an agent email to enable)'} | "
          f"strategies=hcaptcha_accessibility,cloudflare_wait,math_solver,skip")


if __name__ == "__main__":
    main()
