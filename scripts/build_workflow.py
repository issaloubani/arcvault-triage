"""Generate the n8n workflow JSON from the tested sources (prompts/, src/rules.js).

Single source of truth: edit prompts/system.md, prompts/schema.json or src/rules.js, then re-run:
    python scripts/build_workflow.py
Outputs workflow/arcvault-{triage,setup,form,email}.json (no credentials inside).
"""
import json
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODEL = "openai/gpt-oss-120b"
TABLE = "triage_records"
# Fixed ids so re-imports update the same workflows and webhook URLs stay stable.
MAIN_ID, SETUP_ID, FORM_ID, EMAIL_ID = "arcvaultTriage01", "arcvaultSetup001", "arcvaultForm0001", "arcvaultEmail001"
# n8n credentials (secrets live only in n8n; these are references).
API_KEY_CRED = {"httpHeaderAuth": {"id": "arcvaultApiKey01", "name": "ArcVault Intake API Key"}}
LOGIN_CRED = {"httpHeaderAuth": {"id": "arcvaultInboxHd1", "name": "ArcVault Inbox Login (header)"}}
NS = uuid.UUID("6f1c3c2e-6a51-4c55-9a43-0a1d5f0e7b11")

system_prompt = (ROOT / "prompts/system.md").read_text(encoding="utf-8")
schema = json.loads((ROOT / "prompts/schema.json").read_text(encoding="utf-8"))
rules_js = (ROOT / "src/rules.js").read_text(encoding="utf-8")

COLUMNS = [  # (name, type) of the data table; nested fields live in record_json
    ("record_id", "string"), ("received_at", "string"), ("source", "string"),
    ("queue", "string"), ("intended_queue", "string"), ("escalated", "boolean"),
    ("escalation_reasons", "string"), ("category", "string"), ("priority", "string"),
    ("confidence", "number"), ("core_issue", "string"), ("summary", "string"),
    ("record_json", "string"),
]
COLUMN_VALUES = {
    "record_id": "={{ $json.id }}",
    "received_at": "={{ $json.received_at }}",
    "source": "={{ $json.source }}",
    "queue": "={{ $json.queue }}",
    "intended_queue": "={{ $json.intended_queue ?? '' }}",
    "escalated": "={{ $json.escalated }}",
    "escalation_reasons": "={{ $json.escalation_reasons.join(', ') }}",
    "category": "={{ $json.category ?? '' }}",
    "priority": "={{ $json.priority ?? '' }}",
    "confidence": "={{ $json.confidence ?? -1 }}",
    "core_issue": "={{ $json.core_issue ?? '' }}",
    "summary": "={{ $json.summary }}",
    "record_json": "={{ JSON.stringify($json) }}",
}


def node(name, type_, version, pos, parameters, seed=None, **extra):
    return {"id": str(uuid.uuid5(NS, seed or name)), "name": name, "type": f"n8n-nodes-base.{type_}",
            "typeVersion": version, "position": pos, "parameters": parameters, **extra}


def link(*names):
    return {a: {"main": [[{"node": b, "type": "main", "index": 0}]]} for a, b in zip(names, names[1:])}


table_ref = {"__rl": True, "mode": "name", "value": TABLE}

build_request_js = f"""// Prompt and schema are generated from prompts/system.md and prompts/schema.json.
const SYSTEM_PROMPT = {json.dumps(system_prompt)};
const SCHEMA = {json.dumps(schema)};
return {{ json: {{
  ...$json,
  groq_body: {{
    model: {json.dumps(MODEL)},
    temperature: 0,
    messages: [
      {{ role: 'system', content: SYSTEM_PROMPT }},
      {{ role: 'user', content: `Source: ${{$json.source}}\\nMessage:\\n\"\"\"${{$json.message}}\"\"\"` }},
    ],
    response_format: {{ type: 'json_schema', json_schema: {{ name: 'triage', strict: true, schema: SCHEMA }} }},
  }},
}} }};
"""

triage_js = rules_js + """
// --- n8n glue ---
const msg = $('Normalize').item.json;
const content = $json.choices?.[0]?.message?.content ?? null; // null when the Groq call failed after retries
return { json: triage(msg, content, $json.model) };
"""

queues_js = """// Group stored records by queue for a read-only view.
const out = { Engineering: [], Product: [], Billing: [], Support: [], Escalation: [] };
for (const { json: row } of $input.all()) {
  if (!row.record_json) continue; // empty table -> one empty item
  let rec;
  try { rec = JSON.parse(row.record_json); } catch { continue; } // one bad row must not break the whole view
  (out[rec.queue] ||= []).push(rec);
}
return [{ json: out }];
"""

def note(key, pos, width, height, color, content):
    """Sticky note on the canvas (documentation only, never executed)."""
    return node(f"Note: {key}", "stickyNote", 1, pos,
                {"content": content, "width": width, "height": height, "color": color}, seed=f"note:{key}")


INTAKE_URL = "http://localhost:5678/webhook/intake"  # same container: channels skip Cloudflare


def post_to_intake(name, pos, source, message_expr, seed):
    """HTTP node that hands a channel's message to the one triage pipeline."""
    return node(name, "httpRequest", 4.5, pos, {
        "method": "POST", "url": INTAKE_URL,
        "authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth",
        "sendBody": True, "contentType": "json", "specifyBody": "json",
        "jsonBody": f"={{{{ JSON.stringify({{ source: '{source}', message: {message_expr} }}) }}}}",
        "options": {"timeout": 120000}}, seed=seed, credentials=API_KEY_CRED)


Y, QY = 0, 620  # rows: triage pipeline, queues view
nodes = [
    note("overview", [-520, -260], 420, 1080, 7, """## ArcVault Intake & Triage

**What it does:** every support message is classified by an LLM, then plain code routes it to a team queue or flags it for a human.

**Channels** (all end up at the *Intake Webhook*):
- API: `POST /webhook/intake` `{source, message}` (header `X-API-Key` required)
- Web form: workflow *ArcVault Channel: Web Form*
- Email: workflow *ArcVault Channel: Email*

**Read the boxes left → right:**
1. Intake & validation
2. AI: classify + extract
3. Rules: route + escalate
4. Save + reply

**Queues** (bottom row): `GET /webhook/queues` shows every stored record grouped by queue (login header `X-Inbox-Login`, used by the inbox page).

**Design rule:** the LLM only *reads* the message (category, priority, confidence, entities, summary). Every *decision* (queue, escalation, money math) is deterministic code in **Triage Rules**, covered by unit tests.

Model: `openai/gpt-oss-120b` on Groq, temperature 0, strict JSON schema. API key comes from a server secret, never stored in this workflow."""),

    note("intake", [-60, -260], 960, 560, 6, """### ① Intake & validation
**Intake Webhook** receives `{source, message}`.
**Normalize** shapes it into a fixed record: `id`, `source` (default `support_portal`), `received_at` (UTC), trimmed `message`.
**Has Message?** empty message → **Reject 400**, nothing is sent to the AI."""),
    node("Intake Webhook", "webhook", 2.3, [0, Y],
         {"httpMethod": "POST", "path": "intake", "authentication": "headerAuth", "responseMode": "responseNode", "options": {}},
         credentials=API_KEY_CRED, webhookId=str(uuid.uuid5(NS, "intake"))),
    node("Normalize", "set", 3.5, [240, Y], {
        "mode": "manual", "includeOtherFields": False, "options": {},
        "assignments": {"assignments": [
            {"id": str(uuid.uuid5(NS, "a-id")), "name": "id", "type": "string", "value": "={{ $execution.id }}"},
            {"id": str(uuid.uuid5(NS, "a-src")), "name": "source", "type": "string",
             "value": "={{ $json.body.source || 'support_portal' }}"},
            {"id": str(uuid.uuid5(NS, "a-at")), "name": "received_at", "type": "string", "value": "={{ $now.toUTC().toISO() }}"},
            {"id": str(uuid.uuid5(NS, "a-msg")), "name": "message", "type": "string",
             "value": "={{ String($json.body.message ?? '').trim() }}"},
        ]}}),
    node("Has Message?", "if", 2.4, [480, Y], {
        "conditions": {
            "combinator": "and",
            "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "strict", "version": 2},
            "conditions": [{"id": str(uuid.uuid5(NS, "c-msg")), "leftValue": "={{ $json.message }}", "rightValue": "",
                            "operator": {"type": "string", "operation": "notEmpty", "singleValue": True}}],
        },
        "options": {}}),
    node("Reject 400", "respondToWebhook", 1.5, [720, 160], {
        "respondWith": "json", "responseBody": '{"error": "body.message is required"}',
        "options": {"responseCode": 400}}),

    note("ai", [960, -260], 520, 560, 4, """### ② AI: classify + extract
**Build Request** packs the system prompt, the strict JSON schema and the message (generated from `prompts/`).
**Classify (Groq)** calls the LLM once. Returns category, priority, confidence, core issue, identifiers, amounts, urgency, summary.
Retries 5× on rate limits; if it still fails, the record goes to Escalation."""),
    node("Build Request", "code", 2, [1020, Y],
         {"mode": "runOnceForEachItem", "language": "javaScript", "jsCode": build_request_js}),
    node("Classify (Groq)", "httpRequest", 4.5, [1260, Y], {
        "method": "POST", "url": "https://api.groq.com/openai/v1/chat/completions",
        "sendHeaders": True, "specifyHeaders": "keypair",
        "headerParameters": {"parameters": [{"name": "Authorization", "value": "=Bearer {{ $env.GROQ_API_KEY }}"}]},
        "sendBody": True, "contentType": "json", "specifyBody": "json",
        "jsonBody": "={{ JSON.stringify($json.groq_body) }}",
        "options": {"timeout": 60000}},
         retryOnFail=True, maxTries=5, waitBetweenTries=5000, onError="continueRegularOutput"),

    note("rules", [1540, -260], 400, 560, 5, """### ③ Rules: route + escalate
Plain code (`src/rules.js`), no AI.
- Validates the AI output; invalid → Escalation
- Category → queue: Bug & Incident → Engineering, Feature → Product, Billing → Billing, Question → Support
- **Escalation** instead, if any: confidence < 0.70, Incident/Outage, outage words in the message, disputed amount > $500
- `intended_queue` keeps where it would have gone"""),
    node("Triage Rules", "code", 2, [1680, Y],
         {"mode": "runOnceForEachItem", "language": "javaScript", "jsCode": triage_js}),

    note("store", [2000, -260], 520, 560, 3, """### ④ Save + reply
**Save Record** writes one row to the n8n Data Table `triage_records` (full record in `record_json`).
**Respond Record** returns the same JSON record to the caller."""),
    node("Save Record", "dataTable", 1.1, [2060, Y], {
        "resource": "row", "operation": "insert", "dataTableId": table_ref,
        "columns": {"mappingMode": "defineBelow", "value": COLUMN_VALUES, "schema": [
            {"id": c, "displayName": c, "required": False, "defaultMatch": False, "display": True,
             "type": t, "canBeUsedToMatch": True} for c, t in COLUMNS]}}),
    node("Respond Record", "respondToWebhook", 1.5, [2300, Y], {
        "respondWith": "json", "responseBody": "={{ JSON.stringify($('Triage Rules').item.json) }}",
        "options": {"responseCode": 200}}),

    note("queues", [-60, 380], 960, 440, 2, """### Queues view (read-only)
`GET /webhook/queues` → loads every stored record and groups it by queue: Engineering, Product, Billing, Support, Escalation."""),
    node("Queues Webhook", "webhook", 2.3, [0, QY],
         {"httpMethod": "GET", "path": "queues", "authentication": "headerAuth", "responseMode": "responseNode", "options": {}},
         credentials=LOGIN_CRED, webhookId=str(uuid.uuid5(NS, "queues"))),
    node("Load Records", "dataTable", 1.1, [240, QY],
         {"resource": "row", "operation": "get", "dataTableId": table_ref, "returnAll": True},
         alwaysOutputData=True),
    node("Group by Queue", "code", 2, [480, QY],
         {"mode": "runOnceForAllItems", "language": "javaScript", "jsCode": queues_js}),
    node("Respond Queues", "respondToWebhook", 1.5, [720, QY],
         {"respondWith": "json", "responseBody": "={{ JSON.stringify($json) }}", "options": {"responseCode": 200}}),
]

connections = {
    **link("Intake Webhook", "Normalize", "Has Message?"),
    "Has Message?": {"main": [[{"node": "Build Request", "type": "main", "index": 0}],
                              [{"node": "Reject 400", "type": "main", "index": 0}]]},
    **link("Build Request", "Classify (Groq)", "Triage Rules", "Save Record", "Respond Record"),
    **link("Queues Webhook", "Load Records", "Group by Queue", "Respond Queues"),
}

main = {"id": MAIN_ID, "name": "ArcVault Intake & Triage", "nodes": nodes, "connections": connections,
        "settings": {"executionOrder": "v1"}, "pinData": {}}

setup = {
    "id": SETUP_ID, "name": "ArcVault Setup / Reset (create + clear data table)", "settings": {"executionOrder": "v1"}, "pinData": {},
    "nodes": [
        note("setup", [-60, -260], 760, 460, 7, """### Setup / Reset
Creates the `triage_records` Data Table if missing, then deletes all rows.
Use: publish → `POST /webhook/setup` (header `X-API-Key`) once → unpublish.
(Webhook instead of a manual trigger because the `n8n execute` CLI does not load the Data Table module.)"""),
        node("Run Once", "webhook", 2.3, [0, 0],
             {"httpMethod": "POST", "path": "setup", "authentication": "headerAuth", "responseMode": "lastNode", "options": {}},
             credentials=API_KEY_CRED, webhookId=str(uuid.uuid5(NS, "setup"))),
        node("Create Table", "dataTable", 1.1, [240, 0], {
            "resource": "table", "operation": "create", "tableName": TABLE,
            "columns": {"column": [{"name": c, "type": t} for c, t in COLUMNS]},
            "options": {"createIfNotExists": True}}),
        node("Clear Rows", "dataTable", 1.1, [480, 0],
             {"resource": "table", "operation": "clear", "dataTableId": table_ref}),
    ],
    "connections": link("Run Once", "Create Table", "Clear Rows"),
}

# Channel: public web form at /form/support. Form Trigger 2.3 keys its output by field label.
form = {
    "id": FORM_ID, "name": "ArcVault Channel: Web Form", "settings": {"executionOrder": "v1"}, "pinData": {},
    "nodes": [
        note("form", [-60, -300], 760, 500, 7, """### Channel: Web Form
Public page: **/form/support**
1. **Support Form** collects the message
2. **Send to Intake** posts `{source: "web_form", message}` to the main workflow's Intake Webhook (all triage logic lives there)
3. **Show Result** tells the customer the ticket number, category and queue"""),
        node("Support Form", "formTrigger", 2.3, [0, 0], {
            "formTitle": "ArcVault Support",
            "formDescription": "Describe your issue or request. Include account IDs, invoice numbers or error codes if you have them.",
            "formFields": {"values": [
                {"fieldLabel": "Message", "fieldType": "textarea", "requiredField": True,
                 "placeholder": "e.g. Since this morning I get error 403 when logging in…"}]},
            "responseMode": "lastNode", "options": {"path": "support"}},
             seed="form:trigger", webhookId=str(uuid.uuid5(NS, "form-support"))),
        post_to_intake("Send to Intake", [240, 0], "web_form", "$json.Message", "form:post"),
        node("Show Result", "form", 2.3, [480, 0], {
            "operation": "completion", "respondWith": "text",
            "completionTitle": "Thanks, we got it",
            "completionMessage": "=Ticket #{{ $json.id }} · {{ $json.category }} · {{ $json.priority }} priority. "
                                 "{{ $json.escalated ? 'Flagged for human review.' : 'Routed to the ' + $json.queue + ' team.' }}",
            "options": {}}, seed="form:done", webhookId=str(uuid.uuid5(NS, "form-done"))),
    ],
    "connections": link("Support Form", "Send to Intake", "Show Result"),
}

# Channel: email. Needs an IMAP credential (set in the n8n UI); inactive until then.
email = {
    "id": EMAIL_ID, "name": "ArcVault Channel: Email", "settings": {"executionOrder": "v1"}, "pinData": {},
    "nodes": [
        note("email", [-60, -300], 760, 500, 7, """### Channel: Email
support@loubalab.com → Cloudflare Email Routing → Gmail inbox.
1. **New Email (IMAP)** polls for unread mail, marks it read
2. **Send to Intake** posts `{source: "email", message: subject + body}` to the main workflow's Intake Webhook
Setup: pick the IMAP credential on the first node, then publish."""),
        node("New Email (IMAP)", "emailReadImap", 2.1, [0, 0], {
            "mailbox": "INBOX", "postProcessAction": "read", "format": "simple",
            # only mail addressed to support@, so other inbox mail is never triaged
            "options": {"customEmailConfig": '["UNSEEN", ["TO", "support@loubalab.com"]]'}},
             seed="email:trigger"),
        # shortcut: sends the raw plain-text body (quoted replies/signatures included); strip them if noisy.
        post_to_intake("Send to Intake", [240, 0], "email",
                       "('Subject: ' + ($json.subject || '') + '\\n\\n' + ($json.textPlain || '')).trim()", "email:post"),
    ],
    "connections": link("New Email (IMAP)", "Send to Intake"),
}

out = ROOT / "workflow"
out.mkdir(exist_ok=True)
for name, wf in [("arcvault-triage.json", main), ("arcvault-setup.json", setup),
                 ("arcvault-form.json", form), ("arcvault-email.json", email)]:
    (out / name).write_text(json.dumps(wf, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("wrote", out / name)
