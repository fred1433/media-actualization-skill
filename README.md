# media-actualization

A Claude skill for the monthly media actualization: spend replayed from row-level
data, checked against a sample insertion order and the platform invoices, with every
unexplained difference left open for a person.

**The code computes, Claude comments, a person decides.**
`scripts/check_actualization.py` produces every amount, assignment and status, with no
model and no network. Claude writes notes on the exceptions it raises, from its output,
marked *Hypothesis, to verify*; a note never changes a number or closes an exception.
Only a document, a rule or a recorded decision does.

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
source modified after review, mixed time zones. `tests/test_notes.py` replays wrong
but plausible notes (a dollar figure, a platform or campaign name, a reason swapped
between two exceptions, a fact cited from another exception, a one-cent change in the
data) and checks each one is hidden. `tests/test_parity.py` checks that
`web/controller.js`, the browser port, returns exactly what the Python script returns.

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
