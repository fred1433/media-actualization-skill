# Rules the controller enforces

Each rule has a test in `tests/test_controller.py`.

| Rule | Exception | Closes with |
|---|---|---|
| Totals come from row-level data. A draft whose row count equals the tool's default limit is treated as cut. | `truncated_result` | `use_row_level` |
| A draft figure that differs from the replay, even by a few cents, is retired. | `draft_mismatch` | `use_row_level` |
| Clients are assigned by campaign ID, never by name. A renamed campaign keeps its client. | none | |
| An unknown campaign ID stays in the totals under Unassigned, not billed. | `unassigned` | `map_campaign` |
| A credit needs its bill details line and month of service. A credit for another month is listed apart, never netted. | `credit_without_period` | `attach_document` |
| An invoice is attached to a month by its billable activity dates, not its issue date. | `invoice_gap` if unexplained | a document |
| A charge already inside a cost metric is not billed again. | `double_fee` | `remove_line` |
| Delivery above an IO cap needs a decision; it is neither billed nor trimmed by the code. | `io_overage` | `decide_overage` |
| Amounts in another currency are not added; the agreement has no conversion. | `mixed_currency` | a new pull |
| An expected source with no rows blocks the close, even if the other sums are right. | `incomplete_scope` | a new pull |
| One campaign-day is one row. A second report of the same source is not added. | `double_counted` | a new pull |
| A source that changed after review needs a recheck. | `source_changed` | `recheck_source` |
| Sources in different time zones are reported, never redistributed. | notice only | |
