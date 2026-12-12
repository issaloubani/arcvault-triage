"""Generate workflow/arcvault-inbox.json: GET /webhook/inbox serves src/inbox.html (public; the page signs in and fetches /webhook/queues).

Separate from build_workflow.py on purpose: the other workflows are now edited live in n8n,
so this file only ever (re)creates the inbox workflow.
"""
import json
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NS = uuid.UUID("6f1c3c2e-6a51-4c55-9a43-0a1d5f0e7b11")  # same namespace as build_workflow.py
html = (ROOT / "src/inbox.html").read_text(encoding="utf-8")
assert "/webhook/queues" in html and "__DATA__" not in html

# The page is public and holds no data: it signs in with its own form and fetches /webhook/queues.
render_js = f"return [{{ json: {{ html: {json.dumps(html)} }} }}];\n"


def node(name, type_, version, pos, parameters, **extra):
    return {"id": str(uuid.uuid5(NS, "inbox:" + name)), "name": name, "type": f"n8n-nodes-base.{type_}",
            "typeVersion": version, "position": pos, "parameters": parameters, **extra}


def link(*names):
    return {a: {"main": [[{"node": b, "type": "main", "index": 0}]]} for a, b in zip(names, names[1:])}


wf = {
    "id": "arcvaultInbox001", "name": "ArcVault Inbox (triage desk page)", "settings": {"executionOrder": "v1"}, "pinData": {},
    "nodes": [
        node("Note: inbox", "stickyNote", 1, [-60, -300], {"color": 7, "width": 1000, "height": 500, "content":
             "### Inbox page (read-only)\nOpen **/webhook/inbox** in a browser.\n"
             "Returns the page from `src/inbox.html`: public, no data in it. The page has its own sign-in form and loads records from `/webhook/queues` with the `X-Inbox-Login` header.\n"
             "Views: Needs review (escalated), High priority, Low confidence (< 70%), and one per team queue. "
             "It refreshes every 20 s."}),
        node("Inbox Webhook", "webhook", 2.3, [0, 0],
             {"httpMethod": "GET", "path": "inbox", "responseMode": "responseNode", "options": {}},
             webhookId=str(uuid.uuid5(NS, "inbox"))),
        node("Render Page", "code", 2, [240, 0],
             {"mode": "runOnceForAllItems", "language": "javaScript", "jsCode": render_js}),
        node("Respond HTML", "respondToWebhook", 1.5, [480, 0], {
            "respondWith": "text", "responseBody": "={{ $json.html }}",
            "options": {"responseCode": 200, "responseHeaders": {"entries": [
                {"name": "Content-Type", "value": "text/html; charset=utf-8"}]}}}),
    ],
    "connections": link("Inbox Webhook", "Render Page", "Respond HTML"),
}

out = ROOT / "workflow/arcvault-inbox.json"
out.write_text(json.dumps(wf, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print("wrote", out)
