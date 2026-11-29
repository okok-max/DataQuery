const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const source = fs.readFileSync(path.join(__dirname, '../src/components/query-result-utils.ts'), 'utf8');
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText;
const exportsObject = {};
new Function('exports', compiled)(exportsObject);
const { buildResultCsv, formatQueryDuration } = exportsObject;

test('CSV quotes headers and values, handles Chinese, null, zero, false and CRLF', () => {
  assert.equal(buildResultCsv([{ 'a,b': '中文"\r\n内容', n: 0, b: false, empty: null }], ['a,b', 'n', 'b', 'empty']),
    '\uFEFF"a,b",n,b,empty\r\n"中文""\r\n内容",0,false,');
});
test('CSV exports more than 100 rows and preserves their original order', () => {
  const rows = Array.from({ length: 125 }, (_, id) => ({ id }));
  const lines = buildResultCsv(rows, ['id']).slice(1).split('\r\n');
  assert.equal(lines.length, 126);
  assert.equal(lines[1], '0');
  assert.equal(lines[125], '124');
});
test('empty results can still download column headers', () => {
  assert.equal(buildResultCsv([], ['id', 'name']), '\uFEFFid,name');
});
test('duration handles zero, milliseconds, seconds and unavailable historical timing', () => {
  assert.equal(formatQueryDuration(0), '0.0 ms');
  assert.equal(formatQueryDuration(12.34), '12.3 ms');
  assert.equal(formatQueryDuration(1234), '1.23 s');
  for (const value of [undefined, null, NaN, -1, Infinity]) assert.equal(formatQueryDuration(value), '—');
});
