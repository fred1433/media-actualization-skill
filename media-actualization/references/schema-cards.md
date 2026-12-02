# Schema cards

Checked on 2 Dec 2026. Fields marked **documented** come from Funnel's help centre;
fields marked **ours** are added by our normalisation or assumed custom fields.
All data in `examples/` is synthetic.

## funnel_rows.csv: spend, one table for all sources

| | |
|---|---|
| Tool | Funnel connector, `prepare_data` (row-level, no aggregation) |
| Granularity | one row per campaign per day |
| Period | 2026-11-01 to 2026-11-30, each source in its own time zone |
| Currency | USD; Funnel converts currencies automatically by default, the controller refuses any other currency |
| Filters | client's data sources only |

| Field | Origin |
|---|---|
| `Date` | documented built-in field |
| `Connector` | documented built-in field (example values are ours) |
| `Connector name` | documented built-in field (example values are ours) |
| `Data Source name` | documented built-in field |
| `Data Source id` | documented built-in field |
| `Currency` | documented built-in field |
| `Campaign ID` | ours, source dimension, assumed |
| `Campaign Name` | ours, source dimension, assumed |
| `Cost` | ours: a custom cost field per source. Meta: amount spent (assumed). Google Ads: cost (assumed). The Trade Desk: `Advertiser Total Cost`, a metric listed in Funnel's The Trade Desk reports |

Funnel documents no built-in cost field.

| Source | Time zone |
|---|---|
| Meta Ads | account time zone, America/Los_Angeles in the example |
| Google Ads | account time zone, America/New_York in the example |
| The Trade Desk | report time zone chosen at connection, UTC by default, cannot be changed after connecting |

## google_invoice.csv: Google Ads Invoice report

Documented fields: `Invoice ID`, `Invoice Issue Date`, `Billable Activity Start Date`,
`Billable Activity End Date`, `Account Name`, `Account Budget`, `Invoice Total Amount`,
`Regulatory Costs`. One row per account budget per invoice, dated by the invoice issue
date; only for accounts on monthly invoicing. The controller attaches an invoice to a
month by its billable activity dates, never by its issue date.

## documents/google_bill_details.csv: credit lines

Ours, typed from the bill details. Google Ads lists each credit line with its original
month of service and campaign; credits for past invalid activity appear on a later
invoice and do not change campaign data.

## agreement.json, mapping.csv, draft_run.json, review.json, decisions.json

Ours. The agreement is a sample, unsigned. The mapping assigns by campaign ID. The
draft is an injected ad-hoc run used to show the checks. The review records the rows
finance saw. Decisions are the only way an exception closes.

## Sources

- Funnel built-in fields: https://help.funnel.io/en/articles/4529161-funnel-built-in-fields
- Funnel MCP quick start (`query_data` returns up to 500 rows by default; `prepare_data` is row-level): https://help.funnel.io/en/articles/15014203-quick-start-guide-using-funnel-mcp
- Funnel time zones (no conversion; data keeps changing for up to 30 days): https://help.funnel.io/en/articles/2264848-does-funnel-account-for-time-zones
- Funnel currency conversion (automatic by default): https://help.funnel.io/en/articles/29054-how-does-currency-conversion-in-funnel-work
- Funnel Google Ads dimensions and metrics (Invoice report): https://help.funnel.io/en/articles/1933427-google-ads-dimensions-and-metrics
- Funnel The Trade Desk dimensions and metrics: https://help.funnel.io/en/articles/2278500-the-trade-desk-dimensions-and-metrics
- Funnel The Trade Desk connection guide (report time zone): https://help.funnel.io/en/articles/16945315-the-trade-desk-connection-guide
- Google Ads, about invalid traffic (credits): https://support.google.com/google-ads/answer/11182074
- The Trade Desk advertising terms, 1.4, 1.6, 1.10, 5.3: https://www.thetradedesk.com/legal/trade-desk-advertising-terms-6-26-25
