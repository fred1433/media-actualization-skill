---
name: media-actualization
description: Runs the monthly media actualization for one client and one month. Pulls row-level spend, replays every line with a deterministic script, lists exceptions with their evidence, and drafts notes and questions for a human to resolve. Use at month end or on the first business days of a month, when someone asks for an actualization, a spend-versus-IO check, a billing reconciliation across Meta, Google Ads and a DSP, or a recheck after a source changed.
---

# Monthly media actualization

The script computes. You explain. A person decides. Never change a number by hand,
never mark a close as ready, never approve or send an invoice.

## 1. Prepare

1. Read `references/schema-cards.md` and confirm each source matches its card
   (connector, report, granularity, currency, time zone, period).
2. Pull **row-level** data for the period, one row per campaign per day.
   With the Funnel connector, use `prepare_data`. Do not sum a `query_data` table:
   it returns up to 500 rows by default and keeps the rest on the server.
3. Save the pull as `funnel_rows.csv` with the columns of the schema card, and record
   `pulled_at` for each source in `sources.json`.
4. Collect the documents the period needs: the insertion order or agreement, the
   mapping table (campaign ID to client and IO line), the Google Ads invoice
   (Invoice report) and, for any credit, the bill details line.

Exit: every expected source is pulled at row level and its schema card matches.

## 2. Reconcile

Run, from the skill folder:

```
python scripts/check_actualization.py FOLDER --json > result.json
```

Exit code 0 means ready for finance review, 3 means blocked or recheck required,
1 means an input could not be read. Fix input errors before anything else.

## 3. Document

For each exception in `result.json` that is not resolved, write a note:

- `exception_id` and `fingerprint` copied from the result;
- `cites`: the fact IDs of that exception your note relies on;
- `hypothesis`: what probably happened, labelled for the reader as *Hypothesis, to verify*;
- `question`: the document, rule or decision that would close it.

Notes carry no digits, amounts, dates, month or day names, platform, client or
campaign names. The script shows those next to your note, from the data. A note
that breaks this rule, cites another exception's facts, or was written for other
data is hidden by `validate_notes`.

A note never closes an exception.

## 4. Resolve (a person)

Exceptions close only through a recorded decision in `decisions.json`:
`use_row_level`, `attach_document`, `remove_line`, `map_campaign`,
`decide_overage`, `recheck_source`, `confirm_row_count`. Rerun the script after each
decision.

`decide_overage` needs an outcome and the amount the script printed:
`"choice": "bill_with_approval"` with an `approval_ref` (the client's written
approval), `"absorb"` (the agency absorbs it, out of the billable base) or `"cap"`
(billed at the cap, the excess not billed this month). Asking the client is not an
outcome: the line stays blocked until the answer is recorded.

Stop and ask, do not guess, when:
- a source is missing (`incomplete_scope`) or a campaign-day repeats inside a source (`double_counted`);
- a pull has exactly a tool's default row limit (`possibly_truncated`): count the rows in the source;
- the invoice differs from delivery and the credits on file (`invoice_gap`), or the month has more
  than one Google Ads invoice line (`invoice_scope`): this version reconciles one;
- amounts arrive in another currency (`mixed_currency`): the agreement has no conversion;
- a line is above its IO cap (`io_overage`): the account lead decides, the script neither bills nor trims;
- a credit has no bill details line with its month of service, from the same invoice and for a
  campaign on this client's Google Ads line.

Sources ending the month in different time zones are reported, never redistributed.

## 5. Hand to finance

When the script prints `Ready for finance review`, send the sheet, the exceptions
with their resolutions, and the recorded decisions. Finance reviews; you do not
approve.

## Calendar

- First business day: pre-close (v1). Sources are pulled, the sheet is blocked
  until every exception is closed.
- A few business days later: recheck (v2). Pull again; platform data keeps changing
  after month end. If a reviewed source changed, the script raises
  `Source updated after review. Recheck required.`

## Files

- `scripts/check_actualization.py`: the controller, standard library only.
- `references/schema-cards.md`: one card per input file, documented fields separated from ours.
- `references/rules.md`: the business rules the controller enforces, one test each.
- `examples/november-v1`, `examples/november-v2`: a fictional client, end to end.
