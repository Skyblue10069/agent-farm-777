#!/usr/bin/env python3
"""
serve_dashboard.py — tiny Flask server.
If you deploy to Render too, this serves the live dashboard
and /api/live endpoint from the live_feed.json file.
GitHub Pages also works (just open live_dashboard.html directly).
"""
import os, json
from flask import Flask, jsonify, send_file
from pathlib import Path

app = Flask(__name__)
ROOT = Path(__file__).resolve().parent

@app.route('/')
def dashboard():
    return send_file(ROOT / 'live_dashboard.html')

@app.route('/api/live')
def live():
    feed = ROOT / 'live_feed.json'
    if feed.exists():
        return jsonify(json.loads(feed.read_text(encoding='utf-8')))
    return jsonify({'error': 'no data yet', 'total_agents': 777})

@app.route('/api/agents_full')
def agents_full():
    """Full agent roster with everything — skills, memories, lineage, fear, identity."""
    state_file = ROOT / 'state.json'
    if not state_file.exists():
        return jsonify({'agents': []})
    state = json.loads(state_file.read_text(encoding='utf-8'))
    agents = state.get('agents', [])
    out = []
    for a in agents:
        out.append({
            'id': a.get('id'),
            'name': a.get('name'),
            'role': a.get('scaffold_role', a.get('role')),
            'specialist_type': a.get('specialist_type'),
            'team_id': a.get('team_id'),
            'generation': a.get('generation', 1),
            'identity': a.get('identity', {}),
            'skills': a.get('skills', {}),
            'earnings': a.get('earnings', {}),
            'completed_work': a.get('completed_work', 0),
            'failed_work': a.get('failed_work', 0),
            'trust_score': a.get('trust_score', 0),
            'reputation': a.get('reputation', 0),
            'fear_level': a.get('fear_level', 0),
            'fear_state': a.get('fear_state', 'confident'),
            'cloned_from': a.get('cloned_from'),
            'parent_id': a.get('parent_id'),
            'permanent_status': a.get('permanent_status', 'alive'),
            'created_at': a.get('created_at'),
            'died_at': a.get('died_at'),
            'cause_of_death': a.get('cause_of_death'),
            'memories': a.get('memories', [])[-15:],
            'accounts': list(a.get('accounts', {}).keys()) if isinstance(a.get('accounts'), dict) else [],
        })
    return jsonify({'agents': out, 'total': len(out)})

@app.route('/api/brain')
def brain():
    try:
        from collective_brain import CollectiveBrain
        b = CollectiveBrain()
        return jsonify({
            'generation': b.generation['number'],
            'successful_strategies': b.brain.get('successful_strategies', []),
            'scaffold': b.scaffold.get('synthesis', '')[:400],
        })
    except Exception as e:
        return jsonify({'error': str(e)})

@app.route('/health')
def health():
    return 'OK', 200

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)
