# ArcVault Intake & Triage

An n8n workflow that classifies inbound support messages with an LLM, routes them to a team queue and flags the ones that need a human.

- **Model:** `openai/gpt-oss-120b` on Groq (free tier), temperature 0, strict JSON-schema output
- **Design rule:** the LLM reads the message; deterministic code (`src/rules.js`, unit-tested) decides queue and escalation
- **Docs:** [architecture](docs/architecture.md) · [prompts](docs/prompts.md)

## Scope and time

About 2 hours of build, 2.5 with the video (the brief suggests 3–5). The deliverable is the core workflow, `workflow/arcvault-triage.json`, in four steps: normalize → one LLM call → deterministic rules → save. Everything else is thin delivery around it and holds no triage logic: two channel workflows (web form, email) that only POST to the intake webhook, and two read-only pages (Triage Desk, workflow diagrams) so results can be seen without an n8n login.

## Deliverables

| Brief item | Where |
|---|---|
| Working workflow (screen recording, all 5 samples end to end) | [Demo video](#demo-video) (plays in this page) |
| Working workflow (read-only, no login) | https://arcvault.loubalab.com/webhook/flows draws every workflow from its JSON; [`viewer.html`](viewer.html) shows the same on n8n's own canvas when opened locally |
| Working workflow (exported JSON) | [`workflow/`](workflow/): `arcvault-triage.json` is the core pipeline; `-form`, `-email` are the channels; `-inbox` is the Triage Desk page; `-setup` creates or clears the table; `-flows` serves the diagram page |
| Output records for the 5 samples | [`output/records.json`](output/records.json) |
| Prompt documentation | [`docs/prompts.md`](docs/prompts.md) |
| Architecture write-up | [`docs/architecture.md`](docs/architecture.md) |

The exported workflows reference n8n credentials by ID only; no secret is in them.

## Demo video

All 5 samples end to end (3 min).

https://github.com/user-attachments/assets/5568d580-7421-4301-b854-eafd0d0c10d8

Full quality (1080p, 47 MB): [download](https://github.com/issaloubani/arcvault-triage/raw/main/demo/arcvault-demo.mp4) · [`demo/arcvault-demo.mp4`](demo/arcvault-demo.mp4)

## Live demo

| What | URL | Access |
|---|---|---|
| Web form | https://arcvault.loubalab.com/form/support | Public |
| Email | `support@loubalab.com` | Public (picked up within about a minute) |
| API | `POST https://arcvault.loubalab.com/webhook/intake` | Header `X-API-Key` |
| Triage Desk page | https://arcvault.loubalab.com/webhook/inbox | Sign-in form on the page |
| Workflow diagrams (read-only) | https://arcvault.loubalab.com/webhook/flows | Public |
| Records as JSON, by queue | `GET https://arcvault.loubalab.com/webhook/queues` | Header `X-Inbox-Login: base64(user:password)` |

The API key and the Triage Desk login are sent with the submission, not stored in this repo.

```bash
curl -X POST https://arcvault.loubalab.com/webhook/intake \
  -H "Content-Type: application/json" -H "X-API-Key: $ARCVAULT_API_KEY" \
  -d '{"source": "email", "message": "Our dashboard is down for all users since 9am."}'
```

The response is the full triage record. An empty message returns `400`; a missing or wrong key returns `403`.

## Security

- The Groq API key is a Podman secret injected as an environment variable; it is never in the workflow JSON or this repo.
- `POST /webhook/intake` and `POST /webhook/setup` require an `X-API-Key` header (n8n Header Auth). The setup/reset workflow also stays unpublished when not in use.
- The Triage Desk page is public but holds no data: its sign-in form loads records from `/webhook/queues`, which requires an `X-Inbox-Login` header. The web form is public by design, like any support form.
- The customer's message is delimited and marked as data in the prompt; routing never depends on free text the model writes.

## Built with Claude Code

I built this with Claude Code. What it got wrong, and how each was caught and fixed:

- **Overwrote a live page with a stale copy.** Asked to add a login, it rebuilt the Triage Desk page from the local `src/inbox.html`, which was older than the redesign I had made directly in n8n. I noticed the old design live; it was restored from the backup taken before the change. Rule since: the live n8n export is the master copy, patch it rather than regenerate.
- **Login that some browsers never show.** It protected the inbox with n8n basic auth, whose native browser popup does not appear in embedded browsers. Replaced with an in-page sign-in form and header auth on the data endpoint.
- **A viewer that could not work where it put it.** It embedded n8n's official canvas viewer in a webhook page, which stays blank because n8n sandboxes webhook HTML. The viewer stayed as a local file (`viewer.html`) and the public link became a self-drawn SVG diagram.
- **Destructive endpoint without auth.** The setup/reset webhook, which clears the table, had no authentication and relied on staying unpublished. I asked whether it was secured; it now requires the API key too.
- **Docs drifting from the data.** The "still open" notes in `docs/prompts.md` described an earlier run than `output/records.json`. A final review pass caught it before submission.

## Repo layout

```
prompts/system.md, schema.json   the LLM prompt and output schema (copied into the workflow)
src/rules.js                     validation, routing, escalation (runs in the n8n Code node)
src/inbox.html                   Triage Desk page
src/flows.html                   workflow diagram page (draws the JSON as SVG)
tests/rules.test.js              unit tests for rules.js
samples/samples.json             the 5 sample messages
scripts/run_samples.py           sends the samples to the API, writes output/records.json
scripts/build_workflow.py        generates the workflow JSON from prompts/ and src/
scripts/build_inbox.py           generates the inbox workflow from src/inbox.html
scripts/build_flows.py           generates viewer.html and the /webhook/flows page from workflow/*.json
viewer.html                      read-only view of the workflows (n8n-demo component, no login)
scripts/prompt_probe.py          calls Groq directly with the prompt (used while tuning it)
workflow/                        n8n exports
demo/arcvault-demo.mp4           screen recording of the 5 samples
docs/                            architecture and prompt docs
```

## Run it

Requirements: Python 3, Node.js.

```bash
node tests/rules.test.js                  # rules unit tests, no network

export ARCVAULT_API_KEY=...               # PowerShell: $env:ARCVAULT_API_KEY = "..."
python scripts/run_samples.py             # 5 samples -> live API -> output/records.json
python scripts/run_samples.py http://localhost:5678   # same, against a local n8n
```

## Deploy your own

1. Run n8n (tested on 3.5.6) with `N8N_BLOCK_ENV_ACCESS_IN_NODE=false` and a `GROQ_API_KEY` environment variable (a free key from console.groq.com).
2. Import every file in `workflow/` (`n8n import:workflow --input=<file>`, or Import from File in the editor).
3. In n8n, create the credentials: **ArcVault Intake API Key** (Header Auth, name `X-API-Key`), **ArcVault Inbox Login (header)** (Header Auth, name `X-Inbox-Login`, value = base64 of `user:password`), and an IMAP credential for the email channel. Select them on the nodes that show a warning.
4. Run **ArcVault Setup / Reset** once (publish it, `POST /webhook/setup` with the `X-API-Key` header, unpublish) to create the `triage_records` table.
5. Publish the triage, form, email, inbox and flows workflows.

`scripts/build_workflow.py` regenerates the workflow JSON from `prompts/` and `src/rules.js`. Re-importing it replaces edits made in the n8n editor (such as selected credentials), so export from n8n first.
