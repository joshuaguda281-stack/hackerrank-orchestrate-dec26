"""Local browser UI for testing the decision agent.

Usage:
    python3 code/tools/web_ui.py

Then open http://localhost:5050 in your browser.

Pick any case_id from the dropdown, hit "Decide", and see the full
evidence package and structured decision rendered in the page.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import csv
import json

from flask import Flask, jsonify, render_template_string, request

from code import config
from code.agents.decision_agent import DecisionAgent
from code.data.loader import load_dataset

app = Flask(__name__)

print("Loading dataset …")
ds = load_dataset(config.REQUESTS_CSV)
sample_ds = load_dataset(config.SAMPLE_REQUESTS_CSV, sample_mode=True)
agent = DecisionAgent(ds)
req_rows = {r["case_id"]: r for r in ds.requests}
req_rows.update({r["case_id"]: r for r in sample_ds.requests})
print(f"Dataset ready — {len(ds.requests)} scored cases + {len(sample_ds.requests)} sample cases, {len(ds.briefs)} campaign briefs.")

SAMPLE_IDS = sorted({r["case_id"] for r in sample_ds.requests})

HTML = r"""
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Are the Campaigns Working? — Local Demo</title>
<style>
  body{font-family:system-ui,sans-serif;max-width:1100px;margin:30px auto;padding:0 20px;background:#f8f9fa;color:#222}
  h1{color:#1a1a2e;margin-bottom:4px}
  .sub{color:#555;margin-bottom:20px;font-size:.95em}
  .controls{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-bottom:24px}
  select,input{padding:8px 12px;border:1px solid #ccc;border-radius:6px;font-size:.95em;min-width:220px}
  button{padding:9px 22px;background:#1a1a2e;color:#fff;border:none;border-radius:6px;font-size:.95em;cursor:pointer}
  button:hover{background:#333}
  .badge{display:inline-block;padding:2px 8px;border-radius:12px;font-size:.8em;font-weight:600}
  .ok{background:#d4edda;color:#155724}
  .warn{background:#fff3cd;color:#856404}
  .fail{background:#f8d7da;color:#721c24}
  .pending{background:#cce5ff;color:#004085}
  .card{background:#fff;border:1px solid #dee2e6;border-radius:8px;padding:18px 22px;margin-bottom:16px}
  .card h3{margin:0 0 10px;font-size:1em;color:#1a1a2e}
  table{width:100%;border-collapse:collapse;font-size:.9em}
  th{text-align:left;padding:7px 10px;background:#f1f3f5;border-bottom:2px solid #dee2e6}
  td{padding:7px 10px;border-bottom:1px solid #f0f0f0;vertical-align:top}
  tr:last-child td{border-bottom:none}
  .rationale{background:#fffde7;border-left:4px solid #f9a825;padding:14px 18px;border-radius:0 6px 6px 0;font-size:.95em;line-height:1.6}
  .question{background:#e8f4fd;border-left:4px solid #0288d1;padding:12px 18px;border-radius:0 6px 6px 0;font-size:.9em;line-height:1.5;margin-bottom:16px}
  .evidence{font-size:.82em;color:#555;font-family:monospace}
  .alloc-pill{display:inline-block;background:#1a1a2e;color:#fff;padding:4px 12px;border-radius:16px;font-size:.82em;margin:2px}
  pre{background:#f1f3f5;padding:12px;border-radius:6px;font-size:.8em;overflow-x:auto;white-space:pre-wrap;word-break:break-all}
  .spinner{display:none;color:#555;font-size:.9em}
  #error{color:#721c24;background:#f8d7da;padding:12px;border-radius:6px;display:none}
  .metric-row td:nth-child(3){font-weight:600}
</style>
</head>
<body>
<h1>🗂 Are the Campaigns Working?</h1>
<p class="sub">Local decision-agent demo — pick a case and inspect the full evidence-based decision.</p>

<div class="controls">
  <label><strong>Case ID</strong><br>
    <select id="caseSelect">
      <option value="">— choose —</option>
      {% for group, ids in grouped %}
      <optgroup label="{{ group }}">
        {% for cid in ids %}<option value="{{ cid }}">{{ cid }}</option>{% endfor %}
      </optgroup>
      {% endfor %}
    </select>
  </label>
  <label><strong>Or type a case ID</strong><br>
    <input id="caseInput" placeholder="e.g. case_100">
  </label>
  <button onclick="decide()">▶ Decide</button>
  <span class="spinner" id="spin">Computing …</span>
</div>
<div id="error"></div>
<div id="result"></div>

<script>
function decide(){
  const sel=document.getElementById('caseSelect').value;
  const inp=document.getElementById('caseInput').value.trim();
  const cid=inp||sel;
  if(!cid){alert('Select or type a case ID first.');return;}
  document.getElementById('result').innerHTML='';
  document.getElementById('error').style.display='none';
  document.getElementById('spin').style.display='inline';
  fetch('/decide/'+encodeURIComponent(cid))
    .then(r=>r.json())
    .then(data=>{
      document.getElementById('spin').style.display='none';
      if(data.error){
        const e=document.getElementById('error');
        e.textContent=data.error;e.style.display='block';return;
      }
      document.getElementById('result').innerHTML=renderDecision(data);
    })
    .catch(e=>{
      document.getElementById('spin').style.display='none';
      const el=document.getElementById('error');
      el.textContent='Request failed: '+e;el.style.display='block';
    });
}

function statusBadge(s){
  if(!s)return '';
  const cls={'confirmed':'ok','pending':'pending','unavailable':'fail','partial_window':'warn','projected':'warn'}[s]||'';
  return `<span class="badge ${cls}">${s}</span>`;
}

function limitBadge(meets){
  if(meets===true)return '<span class="badge ok">✓ passes</span>';
  if(meets===false)return '<span class="badge fail">✗ fails</span>';
  return '<span class="badge pending">? pending</span>';
}

function renderDecision(d){
  const r=d.request;
  let html='';
  // header
  html+=`<div class="card">
    <h3>📋 Request — ${d.case_id} &nbsp; <span style="font-weight:normal;color:#555">${r.campaign_id} · ${r.as_of}</span></h3>
    <div class="question">${r.question}</div>
    <table><tr>
      <th>Objective</th><th>Success event</th><th>Budget</th>
      <th>Secondary metric</th><th>Operator</th><th>Limit</th>
    </tr><tr>
      <td>${r.objective}</td><td>${r.success_event.replace(/_/g,' ')}</td>
      <td><strong>$${r.budget_usd}</strong></td>
      <td>${r.secondary_metric.replace(/_/g,' ')}</td>
      <td>${r.secondary_operator}</td><td>${r.secondary_limit_pct}%</td>
    </tr></table>
  </div>`;

  // allocations
  const allocs=d.allocations;
  const unalloc=d.unallocated_budget_usd;
  html+=`<div class="card"><h3>💰 Budget allocation</h3>`;
  if(allocs.length===0){
    html+=`<p><em>No allocation — budget left unallocated: <strong>$${unalloc}</strong></em></p>`;
  } else {
    allocs.forEach(a=>{
      html+=`<span class="alloc-pill">${a.ad_variant_id} in ${a.scope.scope_id} → $${a.allocation_usd}</span> `;
    });
    html+=`<span class="alloc-pill" style="background:#6c757d">unallocated $${unalloc}</span>`;
  }
  html+='</div>';

  // metrics
  const metrics=d.decision_metrics;
  if(metrics.length){
    html+=`<div class="card"><h3>📊 Decision metrics (${metrics.length} pairs)</h3>
    <table><tr>
      <th>Ad</th><th>Scope</th>
      <th>Primary (${metrics[0].primary.name})</th><th>Status</th>
      <th>Secondary</th><th>Status</th><th>Limit</th>
    </tr>`;
    metrics.forEach(m=>{
      const funded=allocs.some(a=>a.ad_variant_id===m.ad_variant_id&&a.scope.scope_id===m.scope.scope_id);
      html+=`<tr class="metric-row" style="${funded?'background:#f0fff4':''}">
        <td>${m.ad_variant_id}${funded?' ★':''}</td>
        <td>${m.scope.scope_id}</td>
        <td>${m.primary.value!==null?m.primary.value+' '+m.primary.unit:'—'}</td>
        <td>${statusBadge(m.primary.status)}</td>
        <td>${m.secondary.value!==null?m.secondary.value+'%':'—'}</td>
        <td>${statusBadge(m.secondary.status)}</td>
        <td>${limitBadge(m.secondary.meets_limit)}</td>
      </tr>`;
    });
    html+='</table></div>';
  }

  // creative recommendations
  if(d.creative_recommendations.length){
    html+=`<div class="card"><h3>🎨 Creative recommendations</h3><table>
    <tr><th>Ad</th><th>Element</th><th>Proposed change</th><th>Reference</th></tr>`;
    d.creative_recommendations.forEach(c=>{
      html+=`<tr><td>${c.ad_variant_id||'<em>new</em>'}</td><td>${c.element}</td>
        <td>${c.proposed_change}</td><td>${c.reference||''}</td></tr>`;
    });
    html+='</table></div>';
  }

  // comparisons
  if(d.comparisons.length){
    html+=`<div class="card"><h3>🧪 Comparisons / proposed tests</h3>`;
    d.comparisons.forEach(c=>{
      const badge=c.status==='analyzed'?'<span class="badge ok">analyzed</span>':'<span class="badge pending">proposed</span>';
      html+=`<div style="margin-bottom:12px;padding-bottom:12px;border-bottom:1px solid #eee">
        ${badge} &nbsp; <strong>${c.comparison_id||'(proposed)'}</strong><br>
        <small><strong>Arms:</strong> ${c.arms.join(' vs ')}<br>
        <strong>Varied:</strong> ${c.varied.join(', ')}<br>
        <strong>Held fixed:</strong> ${c.held_fixed.join(', ')}</small>`;
      if(c.finding) html+=`<p style="margin:6px 0 0">${c.finding}</p>`;
      if(c.decision_rule) html+=`<p style="margin:6px 0 0"><em>Switch rule:</em> ${c.decision_rule}</p>`;
      if(c.estimated_cost_usd!=null) html+=`<small>Estimated cost: $${c.estimated_cost_usd} · Available: $${c.available_for_test_usd} · Fits budget: ${c.fits_budget?'✓':'✗'}</small>`;
      html+='</div>';
    });
    html+='</div>';
  }

  // rationale
  html+=`<div class="card"><h3>📝 Rationale</h3><div class="rationale">${d.rationale}</div></div>`;

  // evidence refs
  if(d.evidence_refs.length){
    html+=`<div class="card"><h3>🔗 Evidence citations (${d.evidence_refs.length})</h3>
    <table><tr><th>Source ID</th><th>Detail</th></tr>`;
    d.evidence_refs.slice(0,30).forEach(r=>{
      html+=`<tr><td class="evidence">${r.source_id}</td><td class="evidence">${r.detail}</td></tr>`;
    });
    if(d.evidence_refs.length>30) html+=`<tr><td colspan=2 class="evidence">… and ${d.evidence_refs.length-30} more</td></tr>`;
    html+='</table></div>';
  }

  // raw JSON toggle
  html+=`<div class="card"><h3>📦 Raw JSON</h3>
  <button onclick="this.nextElementSibling.style.display=this.nextElementSibling.style.display==='none'?'block':'none'">Toggle</button>
  <pre style="display:none">${JSON.stringify(d,null,2)}</pre></div>`;

  return html;
}

document.getElementById('caseSelect').addEventListener('change',function(){
  document.getElementById('caseInput').value='';
});
</script>
</body>
</html>
"""


@app.route("/")
def index():
    sample_set = set(SAMPLE_IDS)
    sample_group = [c for c in sorted(req_rows) if c in sample_set]
    scored_group = [c for c in sorted(req_rows) if c not in sample_set]
    grouped = [("Sample cases (37 worked examples)", sample_group),
               ("Scored cases (500)", scored_group)]
    return render_template_string(HTML, grouped=grouped)


@app.route("/decide/<case_id>")
def decide(case_id: str):
    if case_id not in req_rows:
        return jsonify({"error": f"Unknown case_id: {case_id}"}), 404
    try:
        # Use the full corpus for scored cases; fall back to the sample dataset
        # for sample-only case IDs (case_01..case_35, case_636, case_637).
        req = req_rows[case_id]
        result = agent.decide(req)
        row = result.to_csv_row()
        payload = {
            "case_id": result.case_id,
            "request": req_rows[case_id],
            "allocations": json.loads(row["allocations_json"]),
            "unallocated_budget_usd": result.unallocated_budget_usd,
            "decision_metrics": json.loads(row["decision_metrics_json"]),
            "creative_recommendations": json.loads(row["creative_recommendations_json"]),
            "comparisons": json.loads(row["comparisons_json"]),
            "evidence_refs": json.loads(row["evidence_refs_json"]),
            "rationale": row["rationale"],
        }
        return jsonify(payload)
    except Exception as exc:
        import traceback
        return jsonify({"error": str(exc), "trace": traceback.format_exc()}), 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5050, debug=False)
