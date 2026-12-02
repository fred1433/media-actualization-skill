# Rules the controller enforces

Each rule has a test in `tests/test_controller.py` or `tests/test_review_fixes.py`.

| Rule | Exception | Closes with |
|---|---|---|
| Totals come from row-level data. A draft whose row count equals the tool's default limit is treated as cut. Its amount is the sum of the rows it never saw, whatever the client mapping. | `truncated_result` | `use_row_level` |
| A pull whose row count equals a known default limit (500) may be cut, draft or not. | `possibly_truncated` | `confirm_row_count` |
| A draft figure that differs from the replay, even by a few cents, is retired. | `draft_mismatch` | `use_row_level` |
| Clients are assigned by campaign ID, never by name. A renamed campaign keeps its client. | none | |
| An unknown campaign ID stays in the totals under Unassigned, not billed. | `unassigned` | `map_campaign` |
| A credit needs its bill details line and month of service, from the same invoice and for a campaign on the client's line. A credit for another month is listed apart, never netted. | `credit_without_period` | `attach_document` |
| An invoice is attached to a month by its billable activity dates, not its issue date. Invoice minus regulatory costs, delivery and credits must be zero, credit or not. | `invoice_gap` if unexplained | the corrected source or draft, then a recheck (a document alone does not close it) |
| One Google Ads invoice line per month in this version; more are refused, not summed or picked. | `invoice_scope` | a new version |
| A charge already inside a cost metric is not billed again. | `double_fee` | `remove_line` |
| Delivery above an IO cap needs an outcome with its amount: billed with a written approval reference, absorbed, or billed at the cap. Asking for approval keeps it open. | `io_overage` | `decide_overage` |
| Amounts in another currency are not added; the agreement has no conversion. | `mixed_currency` | a new pull |
| An expected source with no rows blocks the close, even if the other sums are right. | `incomplete_scope` | a new pull |
| One campaign-day is one row. Duplicate campaign-day rows within an input source are blocked; the source is not summed. | `double_counted` | a new pull |
| A source that changed after review needs a recheck. | `source_changed` | `recheck_source` |
| Sources in different time zones are reported, never redistributed. | notice only | |
