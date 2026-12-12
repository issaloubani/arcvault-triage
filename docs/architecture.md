# ArcVault Intake & Triage: architecture

## What it does

Every inbound support message, from email, a web form or an API call, is classified by an LLM, enriched with the facts a team needs, routed to a queue, and stored as one JSON record. Messages the system should not handle alone go to an Escalation queue for a human.

The design rests on one rule: **the LLM reads, the code decides.** The model returns category, priority, confidence, entities and a summary. Queue choice, escalation and all arithmetic are plain JavaScript with unit tests, so every routing decision can be explained and tested without calling a model.

## System design

```mermaid
flowchart TB
  subgraph CH["Channel workflows: each posts {source, message}"]
    direction LR
    EM["Email<br/>Cloudflare Email Routing → Gmail → IMAP trigger"]
    FO["Web form<br/>/form/support"]
  end
  API["API<br/>POST /webhook/intake<br/>(X-API-Key)"]
  subgraph CORE["n8n: ArcVault Intake & Triage"]
    direction LR
    N["① Normalize + validate"] --> L["② Groq LLM<br/>one call, strict JSON schema"]
    L --> R["③ Triage Rules<br/>src/rules.js, unit-tested"]
    R --> S["④ Save + reply"]
  end
  EM --> N
  FO --> N
  API --> N
  S --> D[("n8n Data Table<br/>triage_records")]
  D --> I["Triage Desk page<br/>/webhook/inbox"]
  R -. "queue column" .-> Q["Engineering · Product · Billing · Support<br/>or Escalation for a human"]
```

| Piece | Choice | Why |
|---|---|---|
| Orchestration | n8n (self-hosted, free) | Built-in webhook, form and IMAP triggers; the flow is readable as one canvas, with notes on it |
| LLM | `openai/gpt-oss-120b` on Groq, temperature 0 | Free tier, low latency, supports strict JSON-schema output, open weights (Apache 2.0), so it could be self-hosted later |
| Rules | One Code node (`src/rules.js`) | Deterministic and unit-tested; the same file runs in n8n and in `tests/rules.test.js` |
| Storage | n8n Data Table, one row per message, with a `queue` column | No external account needed; re-routing a ticket is one column update |
| Hosting | VPS, rootless Podman, Cloudflare Tunnel to `arcvault.loubalab.com` | Live demo URL; no inbound ports opened on the server |

**What triggers what, and where state is held.** A new email (IMAP), a form submission or an API call starts a run; nothing is scheduled. Each message is processed independently and n8n keeps no state between runs. The only state is the `triage_records` Data Table, one row per message with the full record in `record_json`; n8n's execution log is the audit trail of each run (input, model answer, rule output). The Triage Desk page reads that table on every load.

**Channels are separate small workflows.** Each one turns its input into `{source, message}` and posts it to the intake webhook. All triage logic exists once. A channel can be switched off, or a new one (Slack, chat) added, without touching the tested core. Each channel also ends differently: the API returns the record, the form shows the customer a confirmation, email needs no reply.

**One LLM call per message** returns classification, entities and summary together: one network round trip, one rate-limit unit, and a summary consistent with the label it came with. The cost is that confidence is produced in the same generation as everything else (see Phase 2).

## Routing logic

| Category | Queue | Reason |
|---|---|---|
| Bug Report | Engineering | Needs a code fix |
| Incident/Outage | Engineering | Same owners; always escalated first (below) |
| Feature Request | Product | Roadmap decision, not a fix |
| Billing Issue | Billing | Finance owns invoices and contracts |
| Technical Question | Support | Answerable from docs, no code change |

**Low-confidence fallback:** if confidence is below 0.70, the record goes to Escalation instead. The record keeps `intended_queue`, so the reviewer sees where it would have gone and can confirm it with one change. If the model's answer is missing or invalid (for example, Groq still failing after 5 retries), the record also goes to Escalation, with reason `llm_output_invalid`. No message is dropped.

## Escalation logic

A record is escalated if **any** rule matches. Every matching rule is stored in `escalation_reasons`, so a human sees why.

| Rule | Reason code | Why |
|---|---|---|
| confidence < 0.70 | `low_confidence` | Threshold from the brief; a wrong queue costs more than a human glance |
| category is Incident/Outage | `incident` | Customer-wide impact needs a person now |
| raw message matches "outage", "down for all/everyone", "all users", "multiple users" | `outage_keywords` | Runs on the text, not the model's answer, so it catches an outage the model mislabels |
| Billing Issue with disputed amount > $500 | `billing_over_500` | Example from the brief |
| model output invalid | `llm_output_invalid` | Fail safe, not fail silent |

**Assumption on "billing error > $500":** I read it as the *disputed* amount, `|charged − expected|` when both appear, otherwise the charged amount. Sample 3 ($1,240 billed vs $980 contracted) is a $260 dispute, so it goes to Billing without escalation. If the intent was "any invoice over $500", the change is one line.

**Results on the 5 samples** (`output/records.json`):

| # | Category | Priority | Conf. | Queue |
|---|---|---|---|---|
| 1 | Bug Report | High | 0.96 | Engineering |
| 2 | Feature Request | Low | 0.96 | Product |
| 3 | Billing Issue | High | 0.95 | Billing ($260 disputed) |
| 4 | Technical Question | Low | 0.95 | Support |
| 5 | Incident/Outage | High | 0.96 | **Escalation** (`incident`, `outage_keywords`; intended Engineering) |

## Security

- Groq API key: a Podman secret injected as an environment variable. It is never in the workflow JSON.
- `POST /webhook/intake` requires an `X-API-Key` header (n8n Header Auth credential). The Triage Desk page itself is public but holds no data: it has its own sign-in form and loads records from `/webhook/queues`, which requires an `X-Inbox-Login` header (Header Auth). This replaced basic auth, whose browser popup does not show in some embedded browsers. The form is public by design, like any support form.
- The customer's message is delimited and marked as data in the prompt. Routing does not depend on anything the model writes in free text.

## What changes at production scale

- **Reliability:** n8n queue mode (Redis + workers) for parallel runs; an idempotency key (hash of source + message) so retries and duplicate emails are processed once; an error workflow that alerts on failures.
- **Quality:** a labeled evaluation set (the 5 samples plus every human correction from the Escalation queue), run on every prompt change before release. `prompt_version` and `model` on each record show what produced it.
- **Confidence:** self-reported confidence is not calibrated (0.95-0.96 on every sample, 0.78 on a deliberately mixed message). Replace it with token log-probabilities or self-consistency (3 samples, agreement rate), and tune the threshold on the evaluation set.
- **Cost and latency:** a cascade, with a small fast model first and the larger model only when confidence is low. Groq's free tier allows 8k tokens/minute, which is about 4 messages per minute; a paid tier or a self-hosted model removes that limit.
- **Storage:** Postgres instead of the n8n Data Table, so records can be indexed, reported on and kept separate from the orchestrator.
- **Privacy:** redact personal data before it leaves for a third-party LLM, or run the open-weights model on our own GPUs for sensitive customers.

## Phase 2 (one more week)

1. **Feedback loop:** reviewer decisions in the Escalation queue (approve or change category/queue) are stored and become evaluation cases and few-shot examples.
2. **Split the LLM call:** classification alone, with a calibrated confidence, then enrichment + summary.
3. **Push to real destinations:** a Jira/Linear ticket, Slack channel or Zendesk view per queue, instead of only a table.
4. **Incident grouping:** cluster several reports of the same outage into one incident, so on-call staff get one page instead of twenty.
5. **Customer acknowledgment:** auto-reply with the ticket number and expected response time, by priority.
6. **Validate extraction in code:** check that urgency signals and identifiers actually occur in the message text.
