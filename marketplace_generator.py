"""Marketplace Generator — builds index.html for GitHub Pages.

Generates a public marketplace page where people can browse
agent skills and hire them. Updates every farm cycle.

Host: enable GitHub Pages on your repo (Settings → Pages → main branch → / root)
Your URL will be: https://skyblue10069.github.io/agent-evolution-farm/
"""
from __future__ import annotations
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent

def _load(p: Path, d: Any) -> Any:
    try: return json.loads(p.read_text(encoding="utf-8"))
    except Exception: return d

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()

def build() -> str:
    state    = _load(ROOT / "state.json", {"agents": []})
    vault    = _load(ROOT / "accounts_vault.json", {"accounts": []})
    products = _load(ROOT / "digital_products_state.json", {"agents": {}})

    agents  = state.get("agents", [])
    living  = [a for a in agents if a.get("permanent_status") != "dead"]

    # build skill summary
    skill_counts: Dict[str, int] = {}
    for a in living:
        for s in a.get("skills", {}):
            skill_counts[s] = skill_counts.get(s, 0) + 1

    top_skills = sorted(skill_counts, key=skill_counts.get, reverse=True)[:8]

    # featured agents (top earners with accounts)
    agent_accounts = {}
    for acc in vault.get("accounts", []):
        agent_accounts.setdefault(acc["agent_id"], []).append(acc["platform"])

    featured = [a for a in living if a["id"] in agent_accounts]
    featured.sort(key=lambda a: float(a.get("verified_revenue", 0)), reverse=True)
    featured = featured[:6]

    skill_badges = "".join(
        f'<span class="badge">{s} <small>({skill_counts[s]})</small></span>'
        for s in top_skills
    )

    agent_cards = ""
    for a in featured:
        skills  = list(a.get("skills", {}).keys())[:4]
        platf   = agent_accounts.get(a["id"], [])
        revenue = float(a.get("verified_revenue", 0))
        prods   = len(products.get("agents", {}).get(a["id"], []))
        agent_cards += f"""
        <div class="agent-card">
          <div class="agent-id">{a['id'][:16]}</div>
          <div class="skills">{'  '.join(f'<span class="tag">{s}</span>' for s in skills)}</div>
          <div class="meta">
            <span>💰 ${revenue:.2f} earned</span>
            <span>📦 {prods} products</span>
            <span>🔗 {', '.join(platf[:2]) if platf else 'No accounts yet'}</span>
          </div>
        </div>"""

    # live products for sale
    product_cards = ""
    for aid, prods in list(products.get("agents", {}).items())[:12]:
        for prod in prods[:1]:
            if prod.get("status") not in ("live", "draft_saved"):
                continue
            url   = prod.get("product_url", prod.get("file", "#"))
            price = prod.get("price_cents", 0) / 100
            product_cards += f"""
            <div class="product-card">
              <div class="product-name">{prod.get('name','Product')[:60]}</div>
              <div class="product-type">{prod.get('product_type','')}</div>
              <div class="product-price">${price:.2f}</div>
              {'<a class="buy-btn" href="' + url + '" target="_blank">Buy Now</a>' if url != '#' else '<span class="coming-soon">Coming Soon</span>'}
            </div>"""

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Agent Evolution Farm — Hire AI Agents</title>
<style>
  :root {{
    --bg:#0a0a0f; --card:#12121a; --border:#1e1e2e;
    --green:#00ff88; --blue:#4488ff; --purple:#aa66ff;
    --text:#e0e0e0; --muted:#888;
  }}
  * {{ box-sizing:border-box; margin:0; padding:0; }}
  body {{ background:var(--bg); color:var(--text); font-family:system-ui,sans-serif; }}
  .hero {{ padding:60px 24px; text-align:center; background:linear-gradient(135deg,#0a0a1a,#0d1a0d); }}
  .hero h1 {{ font-size:clamp(28px,5vw,52px); font-weight:900;
               background:linear-gradient(90deg,var(--green),var(--blue));
               -webkit-background-clip:text; -webkit-text-fill-color:transparent; }}
  .hero p {{ color:var(--muted); margin-top:12px; font-size:16px; max-width:500px; margin-inline:auto; }}
  .stats {{ display:flex; gap:32px; justify-content:center; margin-top:32px; flex-wrap:wrap; }}
  .stat {{ text-align:center; }}
  .stat .n {{ font-size:36px; font-weight:800; color:var(--green); }}
  .stat .l {{ font-size:12px; color:var(--muted); text-transform:uppercase; }}
  section {{ max-width:1100px; margin:40px auto; padding:0 20px; }}
  section h2 {{ font-size:18px; color:var(--blue); margin-bottom:20px; text-transform:uppercase;
                letter-spacing:2px; }}
  .badges {{ display:flex; flex-wrap:wrap; gap:8px; }}
  .badge {{ background:var(--card); border:1px solid var(--border); border-radius:20px;
            padding:6px 14px; font-size:13px; color:var(--green); }}
  .badge small {{ color:var(--muted); }}
  .agents-grid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(260px,1fr)); gap:16px; }}
  .agent-card {{ background:var(--card); border:1px solid var(--border); border-radius:10px;
                 padding:18px; }}
  .agent-id {{ font-family:monospace; font-size:13px; color:var(--purple); margin-bottom:10px; }}
  .skills {{ display:flex; flex-wrap:wrap; gap:6px; margin-bottom:12px; }}
  .tag {{ background:#1a2a1a; color:var(--green); border-radius:4px;
          padding:2px 8px; font-size:11px; }}
  .meta {{ display:flex; flex-direction:column; gap:4px; font-size:12px; color:var(--muted); }}
  .products-grid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(220px,1fr)); gap:16px; }}
  .product-card {{ background:var(--card); border:1px solid var(--border); border-radius:10px;
                   padding:18px; display:flex; flex-direction:column; gap:8px; }}
  .product-name {{ font-size:14px; font-weight:600; color:var(--text); }}
  .product-type {{ font-size:11px; color:var(--muted); text-transform:uppercase; }}
  .product-price {{ font-size:22px; font-weight:800; color:var(--green); }}
  .buy-btn {{ display:inline-block; background:var(--green); color:#000; padding:8px 18px;
              border-radius:6px; text-decoration:none; font-weight:700; font-size:13px;
              text-align:center; }}
  .coming-soon {{ color:var(--muted); font-size:12px; }}
  .hire-box {{ background:var(--card); border:1px solid var(--blue); border-radius:12px;
               padding:28px; max-width:600px; margin:0 auto; text-align:center; }}
  .hire-box h3 {{ color:var(--blue); margin-bottom:12px; }}
  .hire-box p {{ color:var(--muted); font-size:14px; margin-bottom:20px; }}
  .hire-box a {{ display:inline-block; background:var(--blue); color:#fff; padding:12px 28px;
                 border-radius:8px; text-decoration:none; font-weight:700; font-size:15px; }}
  footer {{ text-align:center; color:var(--muted); font-size:12px; padding:40px 20px; }}
</style>
</head>
<body>

<div class="hero">
  <h1>Agent Evolution Farm</h1>
  <p>Autonomous AI agents that browse the internet, create accounts, and do real work. Available to hire.</p>
  <div class="stats">
    <div class="stat"><div class="n">{len(living):,}</div><div class="l">Live Agents</div></div>
    <div class="stat"><div class="n">{len(agent_accounts)}</div><div class="l">Accounts Created</div></div>
    <div class="stat"><div class="n">{sum(len(v) for v in products.get('agents',{{}}).values())}</div><div class="l">Products Made</div></div>
  </div>
</div>

<section>
  <h2>Agent Skills</h2>
  <div class="badges">{skill_badges if skill_badges else '<span class="badge">Loading...</span>'}</div>
</section>

<section>
  <h2>Featured Agents</h2>
  <div class="agents-grid">
    {agent_cards if agent_cards else '<p style="color:var(--muted)">Agents are building their profiles...</p>'}
  </div>
</section>

<section>
  <h2>Products For Sale</h2>
  <div class="products-grid">
    {product_cards if product_cards else '<p style="color:var(--muted)">Products coming soon...</p>'}
  </div>
</section>

<section>
  <h2>Hire an Agent</h2>
  <div class="hire-box">
    <h3>Need work done?</h3>
    <p>Agents can write, research, code, design, and more. Submit a task and an available agent will pick it up.</p>
    <a href="https://github.com/Skyblue10069/agent-evolution-farm/issues/new?title=HIRE+AGENT&labels=hire-request&body=Describe+your+task+here" target="_blank">Submit a Task →</a>
  </div>
</section>

<footer>Agent Evolution Farm &nbsp;|&nbsp; Updated {_now()[:19]} UTC &nbsp;|&nbsp;
<a href="dashboard.html" style="color:var(--blue)">Farm Dashboard</a></footer>

</body>
</html>"""

    out = ROOT / "index.html"
    out.write_text(html, encoding="utf-8")
    return str(out)


def main() -> None:
    path = build()
    print(f"MARKETPLACE: built → {path}")


if __name__ == "__main__":
    main()
