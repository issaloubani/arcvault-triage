"""Generate the two read-only views of the n8n workflows (no n8n login needed), from workflow/*.json (no secrets):

- viewer.html: n8n's own canvas (n8n-demo component, an iframe to n8n's hosted preview). Open from disk or any
  static host. It cannot be served from an n8n webhook: n8n sandboxes webhook HTML and the iframe stays blank.
- workflow/arcvault-flows.json: GET /webhook/flows serves src/flows.html, which draws the diagrams itself
  (SVG from node positions and connections), so it works inside the sandbox.
Re-run after exporting the live workflows, so both views match what is deployed.
"""
import copy
import json
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NS = uuid.UUID("6f1c3c2e-6a51-4c55-9a43-0a1d5f0e7b11")  # same namespace as the other builders

FLOWS = [  # (file, tab label, one-line caption)
    ("triage", "Intake & Triage", "The core pipeline: validate → classify with the LLM → routing and escalation rules in code → save → reply."),
    ("form", "Web form", "Channel adapter: a public support form that posts to the intake API and shows the result."),
    ("email", "Email", "Channel adapter: polls the support inbox over IMAP and posts each new email to the intake API."),
    ("inbox", "Triage Desk page", "Serves the Triage Desk page; the page signs in and reads the records from /webhook/queues."),
    ("setup", "Setup / Reset", "Run once: creates the triage_records Data Table, or clears it before a clean run."),
]

flows = []
for key, label, caption in FLOWS:
    wf = json.loads((ROOT / f"workflow/arcvault-{key}.json").read_text(encoding="utf-8"))
    flows.append({"label": label, "caption": caption, "name": wf["name"],
                  "workflow": {"nodes": wf["nodes"], "connections": wf["connections"]}})

page = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ArcVault · Workflows (read-only)</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=Space+Grotesk:wght@600;700&family=JetBrains+Mono:wght@500&display=swap" rel="stylesheet">
<script type="module" src="https://cdn.jsdelivr.net/npm/@n8n_io/n8n-demo-component@1.0.20/n8n-demo.bundled.js"></script>
<style>
:root{--bg:#F4F5F7;--surface:#fff;--ink:#0F1419;--ink-2:#57606A;--rule:#E3E6EA;--accent:#2457F5;
  --head:'Space Grotesk',system-ui,sans-serif;--sans:'Inter',system-ui,sans-serif;--mono:'JetBrains Mono',ui-monospace,monospace}
*{box-sizing:border-box;margin:0}
body{background:var(--bg);color:var(--ink);font:14px/1.5 var(--sans);min-height:100vh;display:flex;flex-direction:column}
button{font:inherit;color:inherit;background:none;border:0;cursor:pointer}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
header{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px 24px;padding:14px 32px;background:var(--surface);border-bottom:1px solid var(--rule)}
.brand{display:flex;align-items:center;gap:12px}
.brand small{display:block;font:500 11px/1.2 var(--mono);letter-spacing:.08em;text-transform:uppercase;color:var(--ink-2)}
.brand h1{font:700 20px/1.2 var(--head);letter-spacing:-.01em}
.ro{font:500 12px/1 var(--mono);color:var(--ink-2);padding:6px 10px;border:1px solid var(--rule);border-radius:99px}
nav{display:flex;flex-wrap:wrap;gap:6px;padding:16px 32px 0}
nav button{height:36px;padding:0 14px;border-radius:8px;font-weight:500;border:1px solid var(--rule);background:var(--surface)}
nav button:hover{border-color:#B9C0C8}
nav button[aria-selected=true]{background:var(--ink);color:#fff;border-color:var(--ink)}
.cap{padding:12px 32px 12px;color:var(--ink-2)}
.cap b{color:var(--ink);font-weight:600}
.stage{flex:1;margin:0 32px 28px;background:var(--surface);border:1px solid var(--rule);border-radius:12px;overflow:hidden;min-height:560px;display:flex}
n8n-demo{display:block;flex:1;--n8n-workflow-min-height:560px}
n8n-demo[hidden]{display:none}
@media (max-width:720px){header,nav,.cap{padding-left:16px;padding-right:16px}.stage{margin:0 16px 20px}}
</style>
</head>
<body>
<header>
  <div class="brand">
    <svg width="32" height="32" viewBox="0 0 32 32" aria-hidden="true"><rect x="1" y="1" width="30" height="30" rx="8" fill="#0F1419"/><path d="M9 22 L16 9 L23 22" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/><path d="M12 18 H20" stroke="#2F6BFF" stroke-width="2.4" stroke-linecap="round"/></svg>
    <div><small>ArcVault Support</small><h1>n8n workflows</h1></div>
  </div>
  <span class="ro">Read-only · each workflow takes ~15 s to load the first time · double-click a node to see its settings</span>
</header>
<nav role="tablist" aria-label="Workflows" id="tabs"></nav>
<p class="cap" id="cap"></p>
<div class="stage" id="stage"></div>
<script type="application/json" id="flows">__FLOWS__</script>
<script>
const FLOWS = JSON.parse(document.getElementById('flows').textContent);
const tabs = document.getElementById('tabs');
const demos = []; // one viewer per tab, created on first visit and kept, so switching back is instant
function show(i) {
  [...tabs.children].forEach((b, j) => b.setAttribute('aria-selected', String(i === j)));
  const f = FLOWS[i];
  const cap = document.getElementById('cap');
  cap.replaceChildren(Object.assign(document.createElement('b'), { textContent: f.name }), ' · ' + f.caption);
  if (!demos[i]) {
    const demo = demos[i] = document.createElement('n8n-demo');
    demo.setAttribute('workflow', JSON.stringify(f.workflow));
    demo.setAttribute('frame', 'false');
    demo.setAttribute('hidecanvaserrors', 'true');
    demo.setAttribute('theme', 'light');
    document.getElementById('stage').append(demo);
  }
  demos.forEach((d, j) => d && (d.hidden = i !== j));
}
FLOWS.forEach((f, i) => {
  const b = document.createElement('button');
  b.setAttribute('role', 'tab'); b.textContent = f.label; b.onclick = () => show(i);
  tabs.append(b);
});
show(0);
</script>
</body>
</html>
"""


def embed(template, data):
    return template.replace("__FLOWS__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))  # no </script> breakout


viewer_flows = copy.deepcopy(flows)
for f in viewer_flows:
    for n in f["workflow"]["nodes"]:
        # shortcut: display-only downgrade, the hosted preview does not know Webhook v2.3 and shows "?"; drop when it does
        if n["type"] == "n8n-nodes-base.webhook":
            n["typeVersion"] = 2
(ROOT / "viewer.html").write_text(embed(page, viewer_flows), encoding="utf-8")
print("wrote viewer.html")

# Self-drawn page, served by n8n at GET /webhook/flows (public, read-only).
flows_html = embed((ROOT / "src/flows.html").read_text(encoding="utf-8"), flows)
render_js = f"return [{{ json: {{ html: {json.dumps(flows_html)} }} }}];\n"


def node(name, type_, version, pos, parameters, **extra):
    return {"id": str(uuid.uuid5(NS, "flows:" + name)), "name": name, "type": f"n8n-nodes-base.{type_}",
            "typeVersion": version, "position": pos, "parameters": parameters, **extra}


def link(*names):
    return {a: {"main": [[{"node": b, "type": "main", "index": 0}]]} for a, b in zip(names, names[1:])}


wf = {
    "id": "arcvaultFlows001", "name": "ArcVault Workflow Viewer (read-only page)", "settings": {"executionOrder": "v1"}, "pinData": {},
    "nodes": [
        node("Note: viewer", "stickyNote", 1, [-60, -260], {"color": 7, "width": 760, "height": 420, "content":
             "### Workflow viewer (public, read-only)\nOpen **/webhook/flows** in a browser.\n"
             "Draws every workflow from its exported JSON (node positions, connections, sticky notes); click a node to see its settings. "
             "Generated by `scripts/build_flows.py` from `workflow/*.json` and `src/flows.html`; rebuild after changing a workflow."}),
        node("Flows Webhook", "webhook", 2.3, [0, 0],
             {"httpMethod": "GET", "path": "flows", "responseMode": "responseNode", "options": {}},
             webhookId=str(uuid.uuid5(NS, "flows"))),
        node("Render Page", "code", 2, [240, 0],
             {"mode": "runOnceForAllItems", "language": "javaScript", "jsCode": render_js}),
        node("Respond HTML", "respondToWebhook", 1.5, [480, 0], {
            "respondWith": "text", "responseBody": "={{ $json.html }}",
            "options": {"responseCode": 200, "responseHeaders": {"entries": [
                {"name": "Content-Type", "value": "text/html; charset=utf-8"}]}}}),
    ],
    "connections": link("Flows Webhook", "Render Page", "Respond HTML"),
}
(ROOT / "workflow/arcvault-flows.json").write_text(json.dumps(wf, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print("wrote workflow/arcvault-flows.json")
