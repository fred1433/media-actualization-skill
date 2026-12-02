"""Build the synthetic November example (deterministic, seeded).

Everything written here is fictional: the client, the sample agreement, the
campaigns, the amounts and the ad-hoc draft. Only the field names marked as
documented in references/schema-cards.md come from Funnel's help centre.

    python tools/generate_example.py            # rewrites examples/november-v1 and -v2
"""
from __future__ import annotations

import csv
import json
import random
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "media-actualization" / "examples"

PERIOD_START = date(2026, 11, 1)
DAYS = 30
ROW_CAP = 500  # query_data default, per Funnel's MCP quick start guide

SOURCES = [
    {
        "id": "meta-crv", "label": "Meta Ads", "connector": "meta_ads", "connector_name": "Meta Ads",
        "data_source_name": "Corvane / Meta", "timezone": "America/Los_Angeles",
        "cost_field": "Amount spent (custom field, assumed)", "line": "meta",
    },
    {
        "id": "gads-crv", "label": "Google Ads", "connector": "google_ads", "connector_name": "Google Ads",
        "data_source_name": "Corvane / Google Ads", "timezone": "America/New_York",
        "cost_field": "Cost (custom field, assumed)", "line": "gads",
    },
    {
        "id": "ttd-crv", "label": "The Trade Desk", "connector": "the_trade_desk", "connector_name": "The Trade Desk",
        "data_source_name": "Corvane / The Trade Desk", "timezone": "UTC",
        "cost_field": "Advertiser Total Cost", "line": "ttd",
    },
]

CAMPAIGNS = {
    "meta-crv": [
        ("23851044201", "CRV_META_ABM_CISO_Retarget", 9400),
        ("23851044202", "CRV_META_ABM_SecOps_Prospect", 11200),
        ("23851044203", "CRV_META_Webinar_ZeroTrust", 8100),
        ("23851044204", "CRV_META_LeadGen_ThreatReport", 12600),
        ("23851044205", "CRV_META_ABM_ITDirector_Video", 10300),
        ("23851044206", "CRV_META_Retarget_Pricing", 7400),
    ],
    "gads-crv": [
        ("19020311", "CRV_GADS_Search_Brand", 6100),
        ("19020312", "CRV_GADS_Search_ZeroTrust", 14800),
        ("19020313", "CRV_GADS_Search_Competitor", 12900),
        ("19020314", "CRV_GADS_PMax_ThreatReport", 11800),
        ("19020315", "CRV_GADS_YouTube_Demand", 10200),
        ("19020316", "CRV_GADS_Search_SIEM", 13300),
        ("19020317", "CRV_GADS_Search_XDR", 9700),
        ("19020318", "CRV_GADS_Demand_CaseStudy", 6400),
    ],
    "ttd-crv": [
        ("ttd-7q2k1", "CRV_TTD_ABM_Bombora_Intent", 15700),
        ("ttd-7q2k2", "CRV_TTD_CTV_Awareness", 14200),
        ("ttd-7q2k3", "CRV_TTD_Display_Retarget", 8400),
        ("ttd-7q2k4", "CRV_TTD_Native_ThreatReport", 6800),
        ("ttd-7q2k5", "CRV_TTD_Audio_Commute", 5900),
    ],
}
# The injected naming problem: an ID the mapping table does not know, a name off-convention.
UNASSIGNED = ("23851044299", "crv-meta-q4-promo-copy", 4300, 18)  # id, name, base cents/day, first day

GOOGLE_CREDIT_CENTS = -41237  # invalid activity, October service (injected)
BOMBORA_DRAFT_LINE_CENTS = 118000  # separate data line in the draft (injected)
# late revisions after month end, in basis points of the row: a few percent, not a new campaign
V2_LATE_CHANGES = {("2026-11-29", "23851044204"): 380, ("2026-11-30", "23851044201"): 290,
                   ("2026-11-30", "23851044204"): 410, ("2026-11-30", "23851044202"): 240}

FIELDS = ["Date", "Connector", "Connector name", "Data Source name", "Data Source id", "Currency",
          "Campaign ID", "Campaign Name", "Cost"]


def money(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}{cents // 100}.{cents % 100:02d}"


def build_rows(rng: random.Random) -> list[dict]:
    rows = []
    for day in range(DAYS):
        d = (PERIOD_START + timedelta(days=day)).isoformat()
        weekday = (PERIOD_START + timedelta(days=day)).weekday()
        for src in SOURCES:
            plan = list(CAMPAIGNS[src["id"]])
            if src["id"] == "meta-crv" and day + 1 >= UNASSIGNED[3]:
                plan.append(UNASSIGNED[:3])
            for cid, name, base in plan:
                factor = 0.78 if weekday >= 5 else 1.0
                cents = int(base * factor * rng.uniform(0.86, 1.14))
                rows.append({
                    "Date": d, "Connector": src["connector"], "Connector name": src["connector_name"],
                    "Data Source name": src["data_source_name"], "Data Source id": src["id"],
                    "Currency": "USD", "Campaign ID": cid, "Campaign Name": name, "Cost": money(cents),
                })
    return rows


def cents(s: str) -> int:
    neg = s.startswith("-")
    whole, _, frac = s.lstrip("-").partition(".")
    v = int(whole) * 100 + int((frac + "00")[:2])
    return -v if neg else v


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def dump(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=True) + "\n")


def main() -> None:
    rng = random.Random(20261201)
    rows = build_rows(rng)
    order = sorted(rows, key=lambda r: (r["Date"], r["Data Source id"], r["Campaign ID"]))
    capped = order[:ROW_CAP]

    # the ad-hoc run summed by client mapping, so the unknown campaign fell outside it too
    known = {cid for camps in CAMPAIGNS.values() for cid, _, _ in camps}
    by_line: dict[str, int] = {}
    for r in capped:
        if r["Campaign ID"] not in known:
            continue
        line = next(s["line"] for s in SOURCES if s["id"] == r["Data Source id"])
        by_line[line] = by_line.get(line, 0) + cents(r["Cost"])

    gads_nov = sum(cents(r["Cost"]) for r in rows if r["Data Source id"] == "gads-crv")

    agreement = {
        "id": "SAMPLE-IO-CRV-2611",
        "title": "Sample agreement",
        "signed": False,
        "client": "Corvane Security (fictional)",
        "period": {"start": "2026-11-01", "end": "2026-11-30"},
        "currency": "USD",
        "currency_conversion": "none",
        "lines": [
            {"line": "meta", "label": "Meta Ads", "source_id": "meta-crv", "cap_cents": 1900000, "clause": "2.1"},
            {"line": "gads", "label": "Google Ads", "source_id": "gads-crv", "cap_cents": 2700000, "clause": "2.1"},
            {"line": "ttd", "label": "The Trade Desk", "source_id": "ttd-crv", "cap_cents": 1600000, "clause": "2.1"},
        ],
        "fee": {"rate_basis_points": 1000, "basis": "billable media", "clause": "4.1"},
        "cost_metric_includes": {"ttd-crv": ["licensed data"]},
        "clauses": {
            "2.1": "Monthly media caps per platform as listed. Spend above a cap is billed only with the client's written approval.",
            "3.2": "The Trade Desk is billed at Advertiser Total Cost, read as TTD's Total Cost: Media Spend, which includes licensed data, plus Fees. No separate data charge.",
            "3.4": "Platform credits are passed back for the month of service they relate to. They are never offset against another month's delivery.",
            "4.1": "Agency fee: 10% of billable media.",
            "5.1": "Amounts are in USD. The agreement provides no currency conversion.",
        },
    }

    def sources_json(pulled: dict[str, str], docs: list[dict]) -> dict:
        return {
            "period": {"start": "2026-11-01", "end": "2026-11-30", "label": "November 2026"},
            "client": {"id": "CRV", "name": "Corvane Security (fictional)"},
            "row_cap_default": ROW_CAP,
            "sources": [
                {"id": s["id"], "label": s["label"], "line": s["line"], "timezone": s["timezone"],
                 "report": "prepare_data, campaign by day", "cost_field": s["cost_field"],
                 "pulled_at": pulled[s["id"]], "expected": True}
                for s in SOURCES
            ],
            "documents": docs,
        }

    mapping = [
        {"Data Source id": src, "Campaign ID": cid, "Client": "CRV", "IO line": next(s["line"] for s in SOURCES if s["id"] == src)}
        for src, camps in CAMPAIGNS.items() for cid, _, _ in camps
    ]

    invoice = [{
        "Invoice ID": "GA-INV-5530177", "Invoice Issue Date": "2026-12-01",
        "Billable Activity Start Date": "2026-11-01", "Billable Activity End Date": "2026-11-30",
        "Account Name": "Corvane Security", "Account Budget": "Corvane FY26 Q4",
        "Invoice Total Amount": money(gads_nov + GOOGLE_CREDIT_CENTS), "Regulatory Costs": "0.00",
    }]
    bill_details = [{
        "Invoice ID": "GA-INV-5530177", "Line type": "Invalid activity",
        "Original month of service": "2026-10", "Campaign ID": "19020313",
        "Campaign Name": "CRV_GADS_Search_Competitor", "Amount": money(GOOGLE_CREDIT_CENTS),
    }]

    draft = {
        "id": "draft-adhoc",
        "made_by": "An ad-hoc run (illustrative)",
        "tool": "query_data",
        "rows_returned": len(capped),
        "sorted_by": ["Date", "Data Source id", "Campaign ID"],
        "row_keys": [f'{r["Date"]}|{r["Data Source id"]}|{r["Campaign ID"]}' for r in capped],
        "lines": [
            {"line": "meta", "label": "Meta Ads", "amount_cents": by_line["meta"], "kind": "media"},
            {"line": "gads", "label": "Google Ads", "amount_cents": by_line["gads"], "kind": "media"},
            {"line": "gads-credit", "label": "Google Ads credit, netted", "amount_cents": GOOGLE_CREDIT_CENTS,
             "kind": "credit", "source_id": "gads-crv", "service_month": None},
            {"line": "ttd", "label": "The Trade Desk", "amount_cents": by_line["ttd"], "kind": "media"},
            {"line": "ttd-data", "label": "Third-party data (Bombora)", "amount_cents": BOMBORA_DRAFT_LINE_CENTS,
             "kind": "data_fee", "source_id": "ttd-crv"},
        ],
    }

    docs_v1 = [
        {"id": "gads-invoice", "label": "Google Ads invoice (Invoice report)", "status": "received", "file": "google_invoice.csv"},
        {"id": "gads-bill-details", "label": "Google Ads bill details, credit lines", "status": "on_request",
         "file": "documents/google_bill_details.csv"},
        {"id": "ttd-invoice", "label": "The Trade Desk month-end invoice", "status": "awaited"},
    ]

    v1 = EX / "november-v1"
    v2 = EX / "november-v2"
    for folder in (v1, v2):
        (folder / "documents").mkdir(parents=True, exist_ok=True)
        dump(folder / "agreement.json", agreement)
        write_csv(folder / "mapping.csv", ["Data Source id", "Campaign ID", "Client", "IO line"], mapping)
        write_csv(folder / "google_invoice.csv", list(invoice[0].keys()), invoice)
        write_csv(folder / "documents" / "google_bill_details.csv", list(bill_details[0].keys()), bill_details)
        dump(folder / "draft_run.json", draft)

    pulled_v1 = {"meta-crv": "2026-12-01T14:05:00Z", "gads-crv": "2026-12-01T14:06:00Z", "ttd-crv": "2026-12-01T14:08:00Z"}
    write_csv(v1 / "funnel_rows.csv", FIELDS, rows)
    dump(v1 / "sources.json", sources_json(pulled_v1, docs_v1))
    dump(v1 / "decisions.json", [])

    rows_v2 = []
    for r in rows:
        r = dict(r)
        bp = V2_LATE_CHANGES.get((r["Date"], r["Campaign ID"]))
        if bp:
            r["Cost"] = money(cents(r["Cost"]) + cents(r["Cost"]) * bp // 10000)
        rows_v2.append(r)
    write_csv(v2 / "funnel_rows.csv", FIELDS, rows_v2)
    pulled_v2 = {"meta-crv": "2026-12-04T14:02:00Z", "gads-crv": "2026-12-04T14:03:00Z", "ttd-crv": "2026-12-04T14:05:00Z"}
    docs_v2 = [dict(d) for d in docs_v1]
    dump(v2 / "sources.json", sources_json(pulled_v2, docs_v2))
    decisions_v1 = [
        {"action": "use_row_level", "by": "Account lead", "at": "2026-12-01T16:10:00Z"},
        {"action": "attach_document", "document": "gads-bill-details", "by": "Account lead", "at": "2026-12-01T16:20:00Z"},
        {"action": "remove_line", "line": "ttd-data", "by": "Account lead", "at": "2026-12-01T16:24:00Z"},
        {"action": "map_campaign", "source_id": "meta-crv", "campaign_id": UNASSIGNED[0], "line": "meta",
         "by": "Account lead", "at": "2026-12-01T16:31:00Z"},
    ]
    dump(v2 / "decisions.json", decisions_v1)
    # v2: the record of the v1 review, as finance would have signed it on 1 Dec
    import sys
    sys.path.insert(0, str(ROOT / "media-actualization" / "scripts"))
    import check_actualization as ca
    b1 = ca.load_bundle(v1)
    r1 = ca.check(b1, decisions_v1)
    assert r1["status"] == "ready_for_finance_review", r1["status"]
    by_src: dict[str, list] = {}
    for r in b1["rows"]:
        by_src.setdefault(r["Data Source id"], []).append(r)
    dump(v2 / "review.json", {
        "reviewed_at": "2026-12-01T16:40:00Z",
        "by": "Finance (pilot role)",
        "status": r1["status"],
        "close_fingerprint": r1["fingerprint"],
        "sources": {sid: ca.rows_hash(rs) for sid, rs in sorted(by_src.items())},
        "rows": {sid: sorted([r["Date"], r["Campaign ID"], r["cost_cents"]] for r in rs) for sid, rs in sorted(by_src.items())},
    })
    print(f"rows {len(rows)}, capped {len(capped)}, first missing {order[ROW_CAP]['Date']}")


if __name__ == "__main__":
    main()
