# ArcVault Intake & Triage: architecture

## What it does

Every inbound message (email, web form or API) is classified by an LLM, enriched, routed to a queue and stored as one JSON record; messages the system should not handle alone go to an Escalation queue for a human. The design rule: **the LLM reads, the code decides.** The model returns category, priority, confidence, entities and a summary; queue choice, escalation and all arithmetic are plain JavaScript with unit tests, so every routing decision can be explained without calling a model.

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

**What triggers what, and where state is held.** A new email (IMAP), a form submission or an API call starts a run; nothing is scheduled. Each message is processed independently and n8n keeps no state between runs. The only state is the `triage_records` Data Table, one row per message with the full record in `record_json`; n8n's execution log is the audit trail of each run (input, model answer, rule output). The Triage Desk page reads that table on every load.

**Channels are separate small workflows.** Each one turns its input into `{source, message}` and posts it to the intake webhook, so all triage logic exists once and a channel can be added or switched off without touching the tested core.

**One LLM call per message** returns classification, entities and summary together: one round trip, one rate-limit unit, and a summary consistent with its label. The cost: confidence comes from the same generation (see Phase 2).

## Routing logic

| Category | Queue | Reason |
|---|---|---|
| Bug Report | Engineering | Needs a code fix |
| Incident/Outage | Engineering | Same owners; always escalated first (below) |
| Feature Request | Product | Roadmap decision, not a fix |
| Billing Issue | Billing | Finance owns invoices and contracts |
| Technical Question | Support | Answerable from docs, no code change |

**Low-confidence fallback:** if confidence is below 0.70, the record goes to the Escalation queue instead; the fallback and the human-review queue are deliberately the same place. The record keeps `intended_queue`, so the reviewer sees where it would have gone and confirms it with one change. If the model's answer is missing or invalid (for example, Groq still failing after 5 retries), the record also goes to Escalation, with reason `llm_output_invalid` and no `intended_queue`. No message is dropped.

## Escalation logic

A record is escalated if **any** rule matches. Every matching rule is stored in `escalation_reasons`, so a human sees why.

| Rule | Reason code | Why |
|---|---|---|
| confidence < 0.70 | `low_confidence` | Threshold from the brief; a wrong queue costs more than a human glance |
| category is Incident/Outage | `incident` | Customer-wide impact needs a person now |
| raw message matches "outage(s)", "down for all/everyone/everybody/us", "all users", "multiple users" | `outage_keywords` | Runs on the text, not the model's answer, so it catches an outage the model mislabels |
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

## What changes at production scale

- **Reliability:** n8n queue mode (Redis + workers), an idempotency key (hash of source + message) so retries and duplicate emails run once, and an error workflow that alerts; tell provider errors apart from invalid answers (today both become `llm_output_invalid`).
- **Quality:** a labeled evaluation set (the samples plus every human correction), run on each prompt change; `prompt_version` and `model` on each record show what produced it.
- **Confidence:** self-reported confidence is not calibrated (0.95-0.96 on every sample). Use log-probabilities or self-consistency and tune the threshold on the evaluation set.
- **Cost and latency:** a small fast model first, the large one only when unsure. Groq's free tier (8k tokens/min) handles about 4 messages per minute; a paid tier or self-hosting removes the limit.
- **Storage and privacy:** Postgres instead of the Data Table; redact personal data before it reaches a third-party LLM, or self-host the open-weights model.

## Phase 2 (one more week)

1. **Feedback loop:** reviewer decisions in the Escalation queue become evaluation cases and few-shot examples.
2. **Split the LLM call:** classification with a calibrated confidence first, then enrichment and summary.
3. **Real destinations:** a Jira/Linear ticket or Slack channel per queue instead of only a table.
4. **Incident grouping:** cluster reports of the same outage into one incident.
5. **Customer contact:** the email channel drops the sender's address today, so a team cannot reply (I found this when reviewing the build). Capture `From` as `contact`, ask for an email on the form, and auto-acknowledge with the ticket number.
6. **Validate extraction in code:** check that urgency signals and identifiers occur in the message text.
