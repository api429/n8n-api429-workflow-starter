const assert = require('node:assert/strict');
const workflow = require('./public/examples/support-ticket.json');
assert.equal(workflow.active, false);
assert.equal(workflow.nodes[1].parameters.options.timeout, 30000);
assert.equal(workflow.connections['API429 Chat'].main[0][0].node, 'Validate queue');
const validate = new Function('$input', workflow.nodes[2].parameters.jsCode);
function run(content, finish_reason = 'stop') {
  const choices = [{ finish_reason, message: { content } }];
  return validate({ first: () => ({ json: { choices } }) });
}
for (const queue of ['billing', 'technical', 'other']) {
  assert.deepEqual(run(JSON.stringify({ queue })), [{ json: { queue } }]);
}
for (const value of ['null', 'oops', '{}', '{"queue":"admin"}', '{"queue":"billing","extra":true}']) {
  assert.throws(() => run(value), /Review manually/);
}
assert.throws(() => run('{"queue":"billing"}', 'length'), /Incomplete/);
console.log('9 routing checks passed');
