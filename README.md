# media-actualization

A Claude skill for the monthly media actualization: spend replayed from row-level
data, checked against a sample insertion order and the available Google Ads invoice,
with every unexplained difference left open for a person.

**The code computes, Claude comments, a person decides.**
`scripts/check_actualization.py` produces every amount, assignment and status, with no
model and no network. Claude writes notes on the exceptions it raises, from its output,
marked *Hypothesis, to verify*; a note never changes a number or closes an exception.
Only a document, a rule or a recorded decision does.

**Scope of this version.** One client and one month, amounts in USD, one Google Ads
invoice line per month (Invoice report), and the clauses of the sample agreement
(caps per platform, credits by month of service, a DSP cost metric that already
includes licensed data, a fee on billable media). Anything outside that scope is
refused with an exception, never guessed: a second invoice line, another currency,
an undeclared source, a pull whose row count equals a tool's default limit. Meta has
no invoice here and the DSP invoice is awaited; their platform cost is used.

Everything in `examples/` is fictional: the client, the agreement, the campaigns,
the amounts and the errors injected for the demo. The input format follows Funnel's
documented built-in fields; cost and campaign fields are assumed custom fields
(see `media-actualization/references/schema-cards.md`, checked 2 Dec 2026).

## Run it

Python 3.10 or later, standard library only.

```sh
# November as pulled on the first business day: blocked, four exceptions (exit 3)
python media-actualization/scripts/check_actualization.py media-actualization/examples/november-v1

# the same month with the four recorded decisions: ready for finance review (exit 0)
python media-actualization/scripts/check_actualization.py media-actualization/examples/november-v1 \
  --decisions media-actualization/examples/november-v2/decisions.json

# the recheck a few days later: a source changed after review (exit 3)
python media-actualization/scripts/check_actualization.py media-actualization/examples/november-v2

# machine-readable result, and the normalised inputs the web page loads
python media-actualization/scripts/check_actualization.py media-actualization/examples/november-v1 --json --bundle-out /tmp/bundle.json
```

Exit codes: 0 ready for finance review, 3 blocked or recheck required, 1 unreadable
input, 2 bad command line.

## Tests

```sh
pip install pytest
python -m pytest -q tests
```

The tests try to break it: a total off by three cents, a renamed campaign, a duplicated
row, a source counted from two reports, a mixed currency, a missing account, an
invoice issued in the next month, a fee already inside a total, an IO overage, a
source modified after review, mixed time zones. Duplicate campaign-day rows within an
input source are blocked. `tests/test_review_fixes.py` replays the counter-examples
raised in review: the truncation amount checked against its own rows before and after
every decision, an invoice $1,000 off while a credit is on the sheet, bill details from
another invoice, a second invoice line, an overage "closed" by asking for approval, a
pull of exactly 500 rows with no draft, a client named with common words.

`tests/test_notes.py` checks how a note is tied to the data, not whether its reasoning
is right. It hides a note that carries a dollar figure, a digit, a platform, client or
campaign name, that cites a fact of another exception, or that was written for other
data (a one-cent change is enough). It cannot tell a sound hypothesis from a wrong one
that cites the right facts: that is why every note is shown as *Hypothesis, to verify*,
and why no note can change a number or close an exception.

`tests/test_parity.py` checks that `web/controller.js`, the browser port, returns
exactly what the Python script returns, on every scenario above.

## Layout

```
media-actualization/            the skill
  SKILL.md                      instructions: prepare, reconcile, document, resolve, hand to finance
  scripts/check_actualization.py
  references/schema-cards.md    one card per input file, documented fields apart from ours
  references/rules.md           the rules, one test each
  examples/november-v1/         pre-close on the first business day
  examples/november-v2/         recheck after a source changed
web/controller.js               the same controller for the browser
tools/generate_example.py       rebuilds the synthetic data (seeded)
tools/record_notes.py           binds the notes Claude wrote to the data they describe
tests/
```

## Install the skill

- Claude Code: copy `media-actualization/` to `.claude/skills/` (project) or `~/.claude/skills/` (personal).
- claude.ai: zip `media-actualization/` and upload it in settings; custom skills need code execution enabled.
- Custom skills do not sync between claude.ai, the API and Claude Code; upload to each surface you use.

Source: https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview (checked 2 Dec 2026).

## Rebuild the example

```sh
python tools/generate_example.py && python tools/record_notes.py
```

Both are deterministic; a rebuild leaves `git diff` empty.
