"""Dashboard Generator — builds dashboard.html every cycle.

Host on GitHub Pages (enable in repo Settings → Pages → main branch)
to get a live public URL showing your farm's activity.

Shows: agent stats, earnings, accounts, teams, detonations, top performers.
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
    state    = _load(ROOT / "state.json",              {"agents": []})
    vault    = _load(ROOT / "accounts_vault.json",     {"accounts": []})
    ledger   = _load(ROOT / "verified_payment_ledger.json", {"payments": []})
    teams    = _load(ROOT / "agent_teams.json",        {"teams": []})
    bombs    = []
    try:
        with (ROOT / "detonations.jsonl").open() as f:
            bombs = [json.loads(l) for l in f if l.strip()]
    except Exception:
        pass

    agents  = state.get("agents", [])
    living  = [a for a in agents if a.get("permanent_status") != "dead"]
    dead    = [a for a in agents if a.get("permanent_status") == "dead"]
    total_rev = sum(float(a.get("verified_revenue", 0)) for a in agents)
    total_acc = len(vault.get("accounts", []))
    payments  = ledger.get("payments", [])

    # top earners
    top = sorted(living, key=lambda a: float(a.get("verified_revenue", 0)), reverse=True)[:10]

    # recent activity from audit log
    recent_events: List[str] = []
    try:
        with (ROOT / "orchestrator_audit.jsonl").open() as f:
            lines = [l for l in f if l.strip()]
            for line in lines[-30:]:
                e = json.loads(line)
                if e.get("event") == "stage_finished" and e.get("status") == "ok":
                    recent_events.append(
                        f"<li>{e.get('at','')[:19]} — {e.get('stage','')} ✓ "
                        f"({e.get('elapsed_s',0):.1f}s)</li>"
                    )
    except Exception:
        pass

    top_rows = "".join(
        f"<tr><td>{a['id'][:20]}</td>"
        f"<td>${float(a.get('verified_revenue',0)):.2f}</td>"
        f"<td>{a.get('completed_work',0)}</td>"
        f"<td>{', '.join(list(a.get('skills',{}).keys())[:3])}</td></tr>"
        for a in top
    )
    bomb_rows = "".join(
        f"<tr><td>{b.get('at','')[:19]}</td>"
        f"<td>{b.get('agent_id','')}</td>"
        f"<td>{b.get('reason','')[:60]}</td></tr>"
        for b in bombs[-10:]
    )

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="300">
<title>Agent Evolution Farm — Dashboard</title>
<style>
  :root {{
    --bg: #0d0d0d; --card: #161616; --border: #2a2a2a;
    --green: #00ff88; --red: #ff4455; --blue: #4488ff;
    --text: #e0e0e0; --muted: #666;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ background: var(--bg); color: var(--text); font-family: 'Courier New', monospace;
          font-size: 13px; padding: 20px; }}
  h1 {{ color: var(--green); font-size: 20px; margin-bottom: 20px; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 12px; margin-bottom: 24px; }}
  .card {{ background: var(--card); border: 1px solid var(--border); border-radius: 6px; padding: 16px; }}
  .card .label {{ color: var(--muted); font-size: 11px; text-transform: uppercase; margin-bottom: 6px; }}
  .card .value {{ font-size: 24px; font-weight: bold; }}
  .green {{ color: var(--green); }}
  .red   {{ color: var(--red); }}
  .blue  {{ color: var(--blue); }}
  section {{ margin-bottom: 28px; }}
  section h2 {{ color: var(--blue); font-size: 13px; text-transform: uppercase;
                letter-spacing: 2px; margin-bottom: 10px; border-bottom: 1px solid var(--border); padding-bottom: 6px; }}
  table {{ width: 100%; border-collapse: collapse; }}
  th, td {{ text-align: left; padding: 6px 10px; border-bottom: 1px solid var(--border); font-size: 12px; }}
  th {{ color: var(--muted); font-weight: normal; }}
  ul {{ list-style: none; padding: 0; }}
  ul li {{ padding: 4px 0; border-bottom: 1px solid var(--border); font-size: 12px; color: var(--muted); }}
  .updated {{ color: var(--muted); font-size: 11px; margin-top: 20px; }}
</style>
</head>
<body>
<h1>⚡ AGENT EVOLUTION FARM</h1>

<div class="grid">
  <div class="card"><div class="label">Total Agents</div><div class="value blue">{len(agents):,}</div></div>
  <div class="card"><div class="label">Living</div><div class="value green">{len(living):,}</div></div>
  <div class="card"><div class="label">Dead</div><div class="value red">{len(dead):,}</div></div>
  <div class="card"><div class="label">Detonations</div><div class="value red">{len(bombs)}</div></div>
  <div class="card"><div class="label">Total Revenue</div><div class="value green">${total_rev:.2f}</div></div>
  <div class="card"><div class="label">Payments</div><div class="value green">{len(payments)}</div></div>
  <div class="card"><div class="label">Accounts Created</div><div class="value blue">{total_acc}</div></div>
  <div class="card"><div class="label">Active Teams</div><div class="value blue">{sum(1 for t in teams.get('teams',[]) if t.get('status')=='active')}</div></div>
</div>

<section>
  <h2>Top Earners</h2>
  <table>
    <tr><th>Agent</th><th>Revenue</th><th>Work Done</th><th>Skills</th></tr>
    {top_rows if top_rows else '<tr><td colspan="4" style="color:var(--muted)">No earnings yet</td></tr>'}
  </table>
</section>

<section>
  <h2>Recent Detonations 💣</h2>
  <table>
    <tr><th>Time</th><th>Agent</th><th>Reason</th></tr>
    {bomb_rows if bomb_rows else '<tr><td colspan="3" style="color:var(--muted)">No detonations</td></tr>'}
  </table>
</section>

<section>
  <h2>Recent Activity</h2>
  <ul>{''.join(recent_events[-15:]) if recent_events else '<li style="color:var(--muted)">No activity logged yet</li>'}</ul>
</section>

<p class="updated">Last updated: {_now()[:19]} UTC &nbsp;|&nbsp; Auto-refreshes every 5 min</p>
</body>
</html>"""

    out = ROOT / "dashboard.html"
    out.write_text(html, encoding="utf-8")
    return str(out)


def main() -> None:
    path = build()
    print(f"DASHBOARD: built → {path}")


if __name__ == "__main__":
    main()
