// node tests/js_runner.js BUNDLE.json [DECISIONS.json]  -> prints {"result", "notes"} as JSON
const fs = require('fs');
const path = require('path');
const A = require(path.join(__dirname, '..', 'web', 'controller.js'));
const bundle = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const decisions = process.argv[3] ? JSON.parse(fs.readFileSync(process.argv[3], 'utf8')) : undefined;
const result = A.check(bundle, decisions);
const notes = bundle.notes ? A.validateNotes(bundle, result) : null;
process.stdout.write(JSON.stringify({ result, notes }));
