// Deterministic validation, routing and escalation. The LLM classifies; this code decides.
// Runs inside the n8n Code node (build script appends the call) and in tests/rules.test.js.

const PROMPT_VERSION = 'v2';
const CONFIDENCE_THRESHOLD = 0.7;
const BILLING_ESCALATION_USD = 500;

const QUEUE_BY_CATEGORY = {
  'Bug Report': 'Engineering',
  'Incident/Outage': 'Engineering',
  'Feature Request': 'Product',
  'Billing Issue': 'Billing',
  'Technical Question': 'Support',
};
const PRIORITIES = ['Low', 'Medium', 'High'];
const URGENCY_LEVELS = ['low', 'medium', 'high'];
// Runs on the raw message, independent of the model, to catch outages it mislabels.
const OUTAGE_RE = /\boutages?\b|\bdown for (all|everyone|everybody|us)\b|\ball users\b|\bmultiple users\b/i;

function validate(llm) {
  const errors = [];
  if (!llm || typeof llm !== 'object') return ['not a JSON object'];
  if (!Object.hasOwn(QUEUE_BY_CATEGORY, llm.category)) errors.push(`bad category: ${llm.category}`);
  if (!PRIORITIES.includes(llm.priority)) errors.push(`bad priority: ${llm.priority}`);
  if (typeof llm.confidence !== 'number' || llm.confidence < 0 || llm.confidence > 1) errors.push(`bad confidence: ${llm.confidence}`);
  if (typeof llm.core_issue !== 'string' || !llm.core_issue.trim()) errors.push('missing core_issue');
  if (typeof llm.summary !== 'string' || !llm.summary.trim()) errors.push('missing summary');
  if (!llm.identifiers || typeof llm.identifiers !== 'object') errors.push('missing identifiers');
  if (!llm.urgency || !URGENCY_LEVELS.includes(llm.urgency.level)) errors.push('bad urgency');
  return errors;
}

function parseLlm(content) {
  if (content && typeof content === 'object') return content;
  try { return JSON.parse(content); } catch { return null; }
}

// Disputed amount = |charged - expected| when both are known, else the charged amount.
function disputedAmount(amounts) {
  if (!amounts || typeof amounts.charged !== 'number') return null;
  return typeof amounts.expected === 'number' ? Math.abs(amounts.charged - amounts.expected) : amounts.charged;
}

function triage(msg, llmContent, model) {
  const base = {
    id: msg.id, source: msg.source, received_at: msg.received_at, message: msg.message,
  };
  const meta = { model: model || null, prompt_version: PROMPT_VERSION };
  const llm = parseLlm(llmContent);
  const errors = validate(llm);

  if (errors.length) {
    // Fail safe, not fail silent: an unparseable answer still reaches a human.
    return {
      ...base,
      category: null, priority: null, confidence: null, core_issue: null,
      identifiers: null, amounts: null, urgency: null,
      queue: 'Escalation', intended_queue: null,
      escalated: true, escalation_reasons: ['llm_output_invalid'],
      validation_errors: errors,
      summary: 'Automatic triage failed: the model output was invalid. Needs manual classification.',
      ...meta,
    };
  }

  const intended = QUEUE_BY_CATEGORY[llm.category];
  const reasons = [];
  if (llm.confidence < CONFIDENCE_THRESHOLD) reasons.push('low_confidence');
  if (llm.category === 'Incident/Outage') reasons.push('incident');
  if (OUTAGE_RE.test(msg.message || '')) reasons.push('outage_keywords');
  const disputed = disputedAmount(llm.amounts);
  if (llm.category === 'Billing Issue' && disputed !== null && disputed > BILLING_ESCALATION_USD) reasons.push('billing_over_500');

  return {
    ...base,
    category: llm.category,
    priority: llm.priority,
    confidence: llm.confidence,
    core_issue: llm.core_issue,
    identifiers: llm.identifiers,
    amounts: { ...llm.amounts, disputed },
    urgency: llm.urgency,
    queue: reasons.length ? 'Escalation' : intended,
    intended_queue: intended,
    escalated: reasons.length > 0,
    escalation_reasons: reasons,
    summary: llm.summary,
    reasoning: llm.reasoning,
    ...meta,
  };
}
