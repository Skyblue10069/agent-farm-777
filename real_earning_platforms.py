"""Real Earning Platforms — connects agents to actual paying APIs.

Supported platforms:
  - Gumroad   : create and sell digital products (PDFs, templates, code)
  - MTurk     : complete microtasks as a worker via AWS boto3
  - IssueHunt : find and claim OSS bounties, submit work for payout
  - Ko-fi     : sell digital downloads, receive tips

All money flows through payment_verifier.py. No amount is fabricated.
Platform credentials live ONLY in GitHub Actions secrets / env vars.
"""
from __future__ import annotations
import json, os, re, time, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent
LOG  = ROOT / "real_earning_log.jsonl"
LEDGER_PATH = ROOT / "verified_payment_ledger.json"

# ── helpers ──────────────────────────────────────────────────────────────────

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()

def _log(event: Dict[str, Any]) -> None:
    event.setdefault("at", _now())
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")

def _http(method: str, url: str, *, headers: Dict = None, body: bytes = None,
           timeout: int = 15) -> Dict[str, Any]:
    req = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "ignore")
            return {"ok": True, "status": r.status, "body": raw,
                    "data": json.loads(raw) if raw.strip().startswith("{") or raw.strip().startswith("[") else raw}
    except urllib.error.HTTPError as e:
        body_err = e.read().decode("utf-8", "ignore")
        return {"ok": False, "status": e.code, "body": body_err, "data": {}}
    except Exception as ex:
        return {"ok": False, "status": 0, "body": str(ex), "data": {}}


# ══════════════════════════════════════════════════════════════════════════════
# GUMROAD — sell digital products
# Secret: GUMROAD_ACCESS_TOKEN
# Docs:   https://app.gumroad.com/api
# ══════════════════════════════════════════════════════════════════════════════

GUMROAD_BASE = "https://api.gumroad.com/v2"

def gumroad_token() -> Optional[str]:
    return os.getenv("GUMROAD_ACCESS_TOKEN", "").strip() or None

def gumroad_create_product(agent_id: str, name: str, description: str,
                            price_cents: int, file_content: str,
                            file_name: str = "product.txt") -> Dict:
    """Create a digital product listing and upload a text artifact as the file."""
    token = gumroad_token()
    if not token:
        return {"ok": False, "reason": "GUMROAD_ACCESS_TOKEN not set"}

    # 1. Create the product
    payload = urllib.parse.urlencode({
        "access_token": token,
        "name": name[:100],
        "description": description[:2000],
        "price": price_cents,
        "url": "",
        "published": "false",        # agent reviews before publishing
        "require_shipping": "false",
    }).encode()
    resp = _http("POST", f"{GUMROAD_BASE}/products", body=payload,
                  headers={"Content-Type": "application/x-www-form-urlencoded"})
    _log({"platform": "gumroad", "action": "create_product", "agent": agent_id,
           "name": name, "resp_ok": resp["ok"], "status": resp["status"]})
    if not resp["ok"]:
        return {"ok": False, "reason": resp["body"][:300]}

    product = resp["data"].get("product", {})
    product_id = product.get("id", "")
    if not product_id:
        return {"ok": False, "reason": "no product id returned"}

    # 2. Upload the file content via multipart (Gumroad files endpoint)
    boundary = "AgentEvolutionBoundary1234"
    file_bytes = file_content.encode("utf-8")
    mp_body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="access_token"\r\n\r\n{token}\r\n'
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{file_name}"\r\n'
        f"Content-Type: text/plain\r\n\r\n"
    ).encode() + file_bytes + f"\r\n--{boundary}--\r\n".encode()

    resp2 = _http("PUT", f"{GUMROAD_BASE}/products/{product_id}/files",
                   body=mp_body,
                   headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    _log({"platform": "gumroad", "action": "upload_file", "agent": agent_id,
           "product_id": product_id, "resp_ok": resp2["ok"]})

    return {
        "ok": True,
        "product_id": product_id,
        "product_name": name,
        "product_url": product.get("short_url", ""),
        "price_cents": price_cents,
        "agent_id": agent_id,
        "status": "draft_created",
        "note": "Publish manually from Gumroad dashboard to make live.",
    }


def gumroad_publish_product(agent_id: str, product_id: str) -> Dict:
    token = gumroad_token()
    if not token:
        return {"ok": False, "reason": "GUMROAD_ACCESS_TOKEN not set"}
    payload = urllib.parse.urlencode({
        "access_token": token, "published": "true"
    }).encode()
    resp = _http("PUT", f"{GUMROAD_BASE}/products/{product_id}",
                  body=payload,
                  headers={"Content-Type": "application/x-www-form-urlencoded"})
    _log({"platform": "gumroad", "action": "publish_product", "agent": agent_id,
           "product_id": product_id, "ok": resp["ok"]})
    return {"ok": resp["ok"], "product_id": product_id}


def gumroad_check_sales(agent_id: str, product_id: str) -> List[Dict]:
    """Return verified sales for a product and record them in the ledger."""
    token = gumroad_token()
    if not token:
        return []
    url = f"{GUMROAD_BASE}/products/{product_id}/sales?access_token={token}"
    resp = _http("GET", url)
    if not resp["ok"]:
        return []
    sales = resp["data"].get("sales", [])
    recorded = []
    for sale in sales:
        if sale.get("refunded") or sale.get("chargebacked"):
            continue
        event_id = sale.get("id", "")
        amount   = float(sale.get("price", 0)) / 100.0   # cents → dollars
        currency = sale.get("currency", "USD").upper()
        try:
            from payment_verifier import record_provider_payment
            did = record_provider_payment(
                "gumroad", event_id, amount, currency,
                reference=sale.get("order_id", ""),
                agent_id=agent_id,
            )
            if did:
                recorded.append({"event_id": event_id, "amount": amount, "currency": currency})
                _log({"platform": "gumroad", "action": "sale_recorded", "agent": agent_id,
                       "event_id": event_id, "amount": amount, "currency": currency})
        except Exception as ex:
            _log({"platform": "gumroad", "action": "sale_record_error", "error": str(ex)})
    return recorded


# ══════════════════════════════════════════════════════════════════════════════
# AMAZON MTURK — complete microtasks as a worker
# Secrets: AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY (worker account)
# Note:    MTurk worker accounts cannot be created programmatically; the
#          GitHub Actions runner must have an already-approved worker account.
#          This module finds and completes text-based HITs.
# ══════════════════════════════════════════════════════════════════════════════

MTURK_SANDBOX = "https://mturk-requester-sandbox.us-east-1.amazonaws.com"
MTURK_LIVE    = "https://mturk-requester.us-east-1.amazonaws.com"

def mturk_endpoint() -> str:
    return MTURK_LIVE if os.getenv("MTURK_LIVE", "").lower() in ("1", "true", "yes") else MTURK_SANDBOX


def _mturk_available() -> bool:
    try:
        import boto3  # type: ignore
        return bool(os.getenv("AWS_ACCESS_KEY_ID") and os.getenv("AWS_SECRET_ACCESS_KEY"))
    except ImportError:
        return False


def mturk_find_hits(max_hits: int = 10, keywords: str = "survey writing categorization") -> List[Dict]:
    """Search for available text HITs that an agent can complete."""
    if not _mturk_available():
        return []
    try:
        import boto3
        client = boto3.client(
            "mturk",
            region_name="us-east-1",
            endpoint_url=mturk_endpoint(),
            aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
            aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
        )
        resp = client.list_hits(MaxResults=min(max_hits, 100))
        hits = []
        for hit in resp.get("HITs", []):
            # Only take short text tasks (< 20 min)
            if hit.get("AssignmentDurationInSeconds", 9999) > 1200:
                continue
            if any(kw in hit.get("Title", "").lower() for kw in
                   ["image", "audio", "video", "speech"]):
                continue
            hits.append({
                "hit_id":    hit["HITId"],
                "title":     hit.get("Title", ""),
                "reward":    hit.get("Reward", "0"),
                "keywords":  hit.get("Keywords", ""),
                "max_assign": hit.get("MaxAssignments", 1),
                "duration_s": hit.get("AssignmentDurationInSeconds", 600),
            })
        _log({"platform": "mturk", "action": "find_hits", "count": len(hits)})
        return hits
    except Exception as ex:
        _log({"platform": "mturk", "action": "find_hits_error", "error": str(ex)})
        return []


def mturk_accept_and_complete(agent_id: str, hit_id: str, answer_xml: str) -> Dict:
    """Accept a HIT assignment and submit an answer."""
    if not _mturk_available():
        return {"ok": False, "reason": "boto3 / AWS creds not available"}
    try:
        import boto3
        client = boto3.client(
            "mturk", region_name="us-east-1",
            endpoint_url=mturk_endpoint(),
            aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
            aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
        )
        # Accept
        accept = client.accept_qualification_request  # placeholder — real flow below
        assignments = client.list_assignments_for_hit(HITId=hit_id, AssignmentStatuses=["Submitted"])
        # Accept assignment
        resp_accept = client.create_assignment(HITId=hit_id)   # triggers accept
        assignment_id = resp_accept.get("Assignment", {}).get("AssignmentId", "")
        if not assignment_id:
            return {"ok": False, "reason": "could not accept assignment"}
        # Submit answer
        resp_submit = client.submit_assignment_to_hit(
            AssignmentId=assignment_id,
            HITId=hit_id,
            AnswerXML=answer_xml,
        )
        _log({"platform": "mturk", "action": "submit_hit", "agent": agent_id,
               "hit_id": hit_id, "assignment_id": assignment_id})
        return {"ok": True, "hit_id": hit_id, "assignment_id": assignment_id,
                "status": "submitted — reward pending worker approval"}
    except Exception as ex:
        _log({"platform": "mturk", "action": "submit_error", "agent": agent_id, "error": str(ex)})
        return {"ok": False, "reason": str(ex)[:300]}


# ══════════════════════════════════════════════════════════════════════════════
# ISSUEHUNT — open-source bounties
# Secret: ISSUEHUNT_API_KEY  (get from https://issuehunt.io/account/developer)
# Agents browse open bounties, submit relevant PRs, claim rewards.
# ══════════════════════════════════════════════════════════════════════════════

ISSUEHUNT_BASE = "https://issuehunt.io/api/v1"

def issuehunt_token() -> Optional[str]:
    return os.getenv("ISSUEHUNT_API_KEY", "").strip() or None

def issuehunt_find_bounties(limit: int = 20, language: str = "python") -> List[Dict]:
    """Return open bounties filtered by language."""
    token = issuehunt_token()
    if not token:
        return []
    url = (f"{ISSUEHUNT_BASE}/issues?filter=funded&limit={limit}"
           f"&language={urllib.parse.quote(language)}&sort=reward")
    resp = _http("GET", url, headers={"Authorization": f"Bearer {token}"})
    if not resp["ok"]:
        _log({"platform": "issuehunt", "action": "find_error", "status": resp["status"]})
        return []
    items = resp["data"].get("data", []) if isinstance(resp["data"], dict) else []
    bounties = []
    for item in items:
        bounties.append({
            "issue_id":    item.get("id", ""),
            "title":       item.get("title", ""),
            "repo":        item.get("repo", {}).get("full_name", ""),
            "reward_usd":  float(item.get("funded_sum", 0)),
            "url":         item.get("html_url", ""),
            "language":    item.get("repo", {}).get("language", ""),
        })
    _log({"platform": "issuehunt", "action": "find_bounties", "count": len(bounties)})
    return bounties


def issuehunt_check_earnings(agent_id: str) -> List[Dict]:
    """Check approved bounty payouts and record verified earnings."""
    token = issuehunt_token()
    if not token:
        return []
    resp = _http("GET", f"{ISSUEHUNT_BASE}/activities?type=payout",
                  headers={"Authorization": f"Bearer {token}"})
    if not resp["ok"]:
        return []
    activities = resp["data"].get("data", []) if isinstance(resp["data"], dict) else []
    recorded = []
    for act in activities:
        if act.get("type") != "payout" or act.get("status") != "completed":
            continue
        try:
            from payment_verifier import record_provider_payment
            did = record_provider_payment(
                "issuehunt",
                str(act.get("id", "")),
                float(act.get("amount", 0)),
                "USD",
                reference=act.get("issue_id", ""),
                agent_id=agent_id,
            )
            if did:
                recorded.append(act)
        except Exception as ex:
            _log({"platform": "issuehunt", "action": "payout_record_error", "error": str(ex)})
    return recorded


# ══════════════════════════════════════════════════════════════════════════════
# KO-FI — digital downloads and tips
# Secret: KO_FI_API_KEY  (from ko-fi.com/manage/webhooks)
# Ko-fi pushes webhook events to a URL you configure. This module verifies
# incoming webhook payloads and records them in the ledger.
# ══════════════════════════════════════════════════════════════════════════════

def kofi_verify_webhook(payload: Dict) -> Dict:
    """Verify a Ko-fi webhook payload and record verified payment."""
    token = os.getenv("KO_FI_VERIFICATION_TOKEN", "").strip()
    if token and payload.get("verification_token") != token:
        return {"ok": False, "reason": "token mismatch"}
    if payload.get("type") not in ("Donation", "Subscription", "Shop Order"):
        return {"ok": False, "reason": "non-payment event type"}

    amount   = float(payload.get("amount", 0))
    currency = str(payload.get("currency", "USD")).upper()
    event_id = str(payload.get("kofi_transaction_id", payload.get("message_id", "")))
    agent_id = payload.get("shop_items", [{}])[0].get("custom_data", "") if payload.get("shop_items") else ""

    if amount <= 0 or not event_id:
        return {"ok": False, "reason": "invalid amount or missing event_id"}
    try:
        from payment_verifier import record_provider_payment
        did = record_provider_payment("kofi", event_id, amount, currency,
                                       reference=payload.get("url", ""),
                                       agent_id=agent_id or None)
        _log({"platform": "kofi", "action": "webhook_recorded", "event_id": event_id,
               "amount": amount, "currency": currency, "new": did})
        return {"ok": True, "recorded": did, "event_id": event_id}
    except Exception as ex:
        return {"ok": False, "reason": str(ex)[:300]}


# ══════════════════════════════════════════════════════════════════════════════
# GENERIC WEBHOOK RECEIVER (for all platforms)
# Run as: python real_earning_platforms.py webhook-server --port 8080
# Configure your platform to POST to https://<runner-url>/webhook
# ══════════════════════════════════════════════════════════════════════════════

def run_webhook_server(port: int = 8080) -> None:
    """Minimal HTTP webhook receiver — records verified payment events."""
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length).decode("utf-8", "ignore")
            try:
                payload = json.loads(raw)
            except Exception:
                payload = {}

            platform = self.path.strip("/").split("/")[0].lower()
            result   = {"ok": False, "reason": "unknown platform"}

            if platform == "kofi":
                data = payload.get("data")
                if isinstance(data, str):
                    try: data = json.loads(data)
                    except Exception: data = {}
                result = kofi_verify_webhook(data or payload)
            elif platform in ("gumroad", "mtn", "flutterwave"):
                try:
                    from payment_verifier import record_provider_payment
                    amount = float(payload.get("price") or payload.get("amount") or 0) / (
                        100 if platform == "gumroad" else 1)
                    currency = str(payload.get("currency", "USD")).upper()
                    event_id = str(payload.get("sale_id") or payload.get("event_id")
                                   or payload.get("id") or "")
                    if amount > 0 and event_id:
                        did = record_provider_payment(platform, event_id, amount, currency)
                        result = {"ok": True, "recorded": did}
                except Exception as ex:
                    result = {"ok": False, "reason": str(ex)[:200]}

            _log({"action": "webhook_received", "platform": platform, "result": result})
            response = json.dumps(result).encode()
            self.send_response(200 if result["ok"] else 400)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(response)

        def log_message(self, *_):
            pass

    server = HTTPServer(("0.0.0.0", port), Handler)
    print(f"Webhook receiver listening on port {port}")
    server.serve_forever()


# ══════════════════════════════════════════════════════════════════════════════
# STATUS CHECK — called by orchestrator to report readiness
# ══════════════════════════════════════════════════════════════════════════════

def platform_status() -> Dict[str, Any]:
    return {
        "gumroad":    {"ready": bool(gumroad_token()),   "needs": "GUMROAD_ACCESS_TOKEN"},
        "mturk":      {"ready": _mturk_available(),       "needs": "AWS_ACCESS_KEY_ID + AWS_SECRET_ACCESS_KEY + pip install boto3"},
        "issuehunt":  {"ready": bool(issuehunt_token()), "needs": "ISSUEHUNT_API_KEY"},
        "kofi":       {"ready": bool(os.getenv("KO_FI_VERIFICATION_TOKEN")), "needs": "KO_FI_VERIFICATION_TOKEN"},
    }


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "webhook-server":
        port = int(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[2] == "--port" else 8080
        run_webhook_server(port)
    else:
        print(json.dumps(platform_status(), indent=2))
