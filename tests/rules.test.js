// Run: node tests/rules.test.js   (no dependencies)
const fs = require('fs');
const path = require('path');
const assert = require('assert');

const src = fs.readFileSync(path.join(__dirname, '../src/rules.js'), 'utf8');
const triage = new Function(`${src}; return triage;`)();

const msg = (message) => ({ id: '1', source: 'email', received_at: 'now', message });
const llm = (over) => ({
  reasoning: 'r', category: 'Bug Report', priority: 'High', confidence: 0.9,
  core_issue: 'x', identifiers: { account_ids: [], invoice_numbers: [], error_codes: [], other: [] },
  amounts: { charged: null, expected: null, currency: null },
  urgency: { level: 'high', signals: [] }, summary: 's', ...over,
});

// Routing by category
assert.strictEqual(triage(msg('login 403'), llm()).queue, 'Engineering');
assert.strictEqual(triage(msg('export please'), llm({ category: 'Feature Request' })).queue, 'Product');
assert.strictEqual(triage(msg('sso?'), llm({ category: 'Technical Question' })).queue, 'Support');

// Low confidence escalates, keeps intended queue
let r = triage(msg('hmm'), llm({ confidence: 0.69 }));
assert.deepStrictEqual([r.queue, r.intended_queue, r.escalation_reasons], ['Escalation', 'Engineering', ['low_confidence']]);
assert.strictEqual(triage(msg('hmm'), llm({ confidence: 0.7 })).escalated, false); // threshold is "below 70%"

// Incident + keywords
r = triage(msg('Dashboard down. Multiple users affected.'), llm({ category: 'Incident/Outage' }));
assert.deepStrictEqual(r.escalation_reasons, ['incident', 'outage_keywords']);
assert.ok(triage(msg('we have an outage'), llm()).escalation_reasons.includes('outage_keywords'));

for (const text of ['we keep having outages', 'the site is down for us', 'down for everybody']) {
  assert.ok(triage(msg(text), llm()).escalation_reasons.includes('outage_keywords'), text);
}

// Billing: disputed amount, not invoice total
r = triage(msg('invoice'), llm({ category: 'Billing Issue', amounts: { charged: 1240, expected: 980, currency: 'USD' } }));
assert.deepStrictEqual([r.queue, r.amounts.disputed], ['Billing', 260]);
r = triage(msg('invoice'), llm({ category: 'Billing Issue', amounts: { charged: 1600, expected: 980, currency: 'USD' } }));
assert.deepStrictEqual(r.escalation_reasons, ['billing_over_500']);
r = triage(msg('invoice'), llm({ category: 'Billing Issue', amounts: { charged: 700, expected: null, currency: 'USD' } }));
assert.deepStrictEqual(r.escalation_reasons, ['billing_over_500']); // unknown expected -> use charged

// Invalid model output never drops the message
for (const bad of ['not json', '{}', JSON.stringify(llm({ category: 'Spam' })), JSON.stringify(llm({ confidence: 7 })), JSON.stringify(llm({ category: 'toString' }))]) {
  r = triage(msg('x'), bad);
  assert.deepStrictEqual([r.queue, r.escalation_reasons], ['Escalation', ['llm_output_invalid']]);
}
// String content (as returned by the API) is parsed
assert.strictEqual(triage(msg('x'), JSON.stringify(llm())).queue, 'Engineering');

console.log('rules: all tests passed');
