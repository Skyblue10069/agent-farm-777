#!/usr/bin/env python3
"""
main_render.py — Render.com entry point.
Flask server stays alive 24/7.
APScheduler runs all 777 agents every 30 minutes.
"""
import os, logging, threading
from flask import Flask, jsonify, render_template_string
from apscheduler.schedulers.background import BackgroundScheduler
from pathlib import Path
import json

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
log = logging.getLogger(__name__)

app = Flask(__name__)
ROOT = Path(__file__).resolve().parent

def _load(p, d=None):
    try: return json.loads(p.read_text(encoding='utf-8'))
    except: return d or {}

# ── Init agents on boot ───────────────────────────────────────────────────────

def boot():
    state_file = ROOT / 'state.json'
    if not state_file.exists():
        log.info("First boot — spawning 777 agents...")
        try:
            from init_777 import spawn_agents
            spawn_agents()
        except Exception as e:
            log.error(f"Init error: {e}")

# ── Cycle runner ─────────────────────────────────────────────────────────────

def run_cycle():
    try:
        log.info("Starting farm cycle...")
        from orchestrator_777 import run_cycle as _run
        _run()
        log.info("Farm cycle complete.")
    except Exception as e:
        log.error(f"Cycle error: {e}")

# ── API routes ────────────────────────────────────────────────────────────────

@app.route('/health')
def health():
    return 'OK', 200

@app.route('/api/status')
def status():
    state = _load(ROOT / 'state.json')
    agents = state.get('agents', [])
    alive  = [a for a in agents if a.get('permanent_status') != 'dead']
    ledger = _load(ROOT / 'verified_payment_ledger.json', {'payments': []})
    total  = sum(float(p.get('amount_xaf', 0)) for p in ledger.get('payments', []))
    return jsonify({
        'total_agents': len(agents),
        'alive': len(alive),
        'cycle': state.get('cycle', 0),
        'generation': state.get('generation', 1),
        'total_earned_xaf': total,
        'uptime': 'live'
    })

@app.route('/api/agents')
def agents():
    state = _load(ROOT / 'state.json')
    agents = state.get('agents', [])
    # return summary only (777 agents is a lot of data)
    by_role = {}
    for a in agents:
        role = a.get('scaffold_role', 'worker').split('_')[0]
        by_role[role] = by_role.get(role, 0) + 1
    return jsonify({'by_role': by_role, 'total': len(agents)})

@app.route('/api/earnings')
def earnings():
    ledger = _load(ROOT / 'verified_payment_ledger.json', {'payments': []})
    return jsonify(ledger)

@app.route('/api/activity')
def activity():
    audit = ROOT / 'audit_777.jsonl'
    entries = []
    if audit.exists():
        lines = audit.read_text().strip().split('\n')
        for line in lines[-50:]:
            try: entries.append(json.loads(line))
            except: pass
    return jsonify(list(reversed(entries)))

@app.route('/api/brain')
def brain_status():
    try:
        from collective_brain import CollectiveBrain
        b = CollectiveBrain()
        return jsonify({
            'generation': b.generation['number'],
            'successful_strategies': b.brain.get('successful_strategies', []),
            'knowledge_domains': list(b.brain.get('knowledge_base', {}).keys()),
            'scaffold': b.scaffold.get('synthesis', '')[:300],
        })
    except Exception as e:
        return jsonify({'error': str(e)})

@app.route('/')
def dashboard():
    try:
        dash = (ROOT / 'dashboard.html')
        if dash.exists():
            return dash.read_text(encoding='utf-8')
    except: pass
    state = _load(ROOT / 'state.json')
    cycle = state.get('cycle', 0)
    alive = len([a for a in state.get('agents',[]) if a.get('permanent_status') != 'dead'])
    return f"""<!DOCTYPE html><html><head><meta charset=UTF-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>Farm 777</title>
<style>
body{{background:#07090f;color:#e8eaf0;font-family:system-ui;padding:20px;max-width:480px;margin:auto}}
h1{{font-size:22px;font-weight:900;margin-bottom:4px}}
.card{{background:#0f1219;border:1px solid #1a2035;border-radius:14px;padding:16px;margin:12px 0}}
.big{{font-size:36px;font-weight:900;color:#22c55e}}
.muted{{color:#6b7694;font-size:12px}}
a{{color:#3b82f6;text-decoration:none}}
</style></head><body>
<h1>🤖 Agent Farm 777</h1>
<p class=muted>Live 24/7 on Render</p>
<div class=card><div class=muted>Alive Agents</div><div class=big>{alive}</div></div>
<div class=card><div class=muted>Cycle</div><div class=big style=color:#3b82f6>{cycle}</div></div>
<div class=card>
  <div class=muted>API endpoints</div>
  <div style=margin-top:8px;line-height:2;font-size:13px>
    <a href=/api/status>/api/status</a><br>
    <a href=/api/agents>/api/agents</a><br>
    <a href=/api/earnings>/api/earnings</a><br>
    <a href=/api/activity>/api/activity</a><br>
    <a href=/api/brain>/api/brain</a>
  </div>
</div>
</body></html>"""

# ── Boot + scheduler ──────────────────────────────────────────────────────────

if __name__ == '__main__':
    boot()

    # First cycle in background immediately
    threading.Thread(target=run_cycle, daemon=True).start()

    # Then every 30 minutes
    scheduler = BackgroundScheduler()
    scheduler.add_job(run_cycle, 'interval', minutes=30, id='farm_cycle')
    scheduler.start()

    port = int(os.environ.get('PORT', 5000))
    log.info(f"Farm 777 live on port {port}")
    app.run(host='0.0.0.0', port=port, debug=False)
