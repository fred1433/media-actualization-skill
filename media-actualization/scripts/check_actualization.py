#!/usr/bin/env python3
"""Monthly media actualization controller. No model, no network, standard library only.

The code computes every amount, assignment and status. Claude only writes notes
about the exceptions this script raises, and a note never changes a number or
closes an exception: a document, a rule or a recorded human decision does.

Usage:
    python check_actualization.py FOLDER [--decisions FILE] [--json] [--bundle-out FILE]

Exit codes: 0 ready for finance review, 3 blocked or recheck required,
1 unreadable input, 2 bad command line.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

ROW_FIELDS = ["Date", "Connector", "Connector name", "Data Source name", "Data Source id", "Currency",
              "Campaign ID", "Campaign Name", "Cost"]
SOURCE_CHANGED = "Source updated after review. Recheck required."
STATUS_LABELS = {
    "blocked": "Blocked",
    "recheck_required": "Recheck required",
    "ready_for_finance_review": "Ready for finance review",
}
INJECTED_KINDS = {"truncated_result", "credit_without_period", "double_fee", "unassigned", "source_changed"}
OVERAGE_CHOICES = {
    "bill_with_approval": "Billed in full, with the client's written approval",
    "absorb": "Absorbed by the agency, not billed",
    "cap": "Billed at the cap; the excess is not billed this month",
}


class InputError(Exception):
    pass


# ---------------------------------------------------------------- helpers

def canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha(obj) -> str:
    return hashlib.sha256(canon(obj).encode("utf-8")).hexdigest()


def to_cents(text: str, where: str) -> int:
    s = (text or "").strip()
    if not re.fullmatch(r"-?\d+(\.\d{1,2})?", s):
        raise InputError(f"{where}: amount {text!r} is not a plain number with at most two decimals")
    neg = s.startswith("-")
    whole, _, frac = s.lstrip("-").partition(".")
    v = int(whole) * 100 + int((frac + "00")[:2])
    return -v if neg else v


def fmt(cents: int | None) -> str:
    if cents is None:
        return "n/a"
    sign = "-" if cents < 0 else ""
    c = abs(cents)
    return f"{sign}${c // 100:,}.{c % 100:02d}"


def fact(fid: str, label: str, value, unit: str) -> dict:
    return {"id": fid, "label": label, "value": value, "unit": unit}


def rows_hash(rows: list[dict]) -> str:
    keyed = sorted([r["Date"], r["Campaign ID"], r["Campaign Name"], r["cost_cents"], r["Currency"]] for r in rows)
    return sha(keyed)


# ---------------------------------------------------------------- loading

def _read_json(path: Path):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        raise InputError(f"missing file: {path}")
    except json.JSONDecodeError as e:
        raise InputError(f"{path}: not valid JSON ({e})")


def _read_csv(path: Path) -> list[dict]:
    try:
        with path.open(newline="") as f:
            return list(csv.DictReader(f))
    except FileNotFoundError:
        raise InputError(f"missing file: {path}")


def _read_draft(path: Path):
    if not path.exists():
        return None
    draft = _read_json(path)
    if not isinstance(draft.get("row_keys"), list):
        raise InputError(f"{path}: row_keys missing (Date|Data Source id|Campaign ID of each row the draft summed)")
    return draft


def load_bundle(folder: str | Path) -> dict:
    folder = Path(folder)
    if not folder.is_dir():
        raise InputError(f"not a folder: {folder}")
    src = _read_json(folder / "sources.json")
    raw = _read_csv(folder / "funnel_rows.csv")
    if raw and set(ROW_FIELDS) - set(raw[0].keys()):
        raise InputError(f"funnel_rows.csv: missing columns {sorted(set(ROW_FIELDS) - set(raw[0].keys()))}")
    rows = []
    for i, r in enumerate(raw, start=2):
        row = {k: r[k] for k in ROW_FIELDS if k != "Cost"}
        row["cost_cents"] = to_cents(r["Cost"], f"funnel_rows.csv line {i}")
        rows.append(row)
    invoice = []
    inv_path = folder / "google_invoice.csv"
    if inv_path.exists():
        for i, r in enumerate(_read_csv(inv_path), start=2):
            r = dict(r)
            r["total_cents"] = to_cents(r.pop("Invoice Total Amount"), f"google_invoice.csv line {i}")
            r["regulatory_cents"] = to_cents(r.pop("Regulatory Costs") or "0", f"google_invoice.csv line {i}")
            invoice.append(r)
    documents = {}
    for d in src.get("documents", []):
        doc = dict(d)
        if d["id"] == "gads-bill-details" and d.get("file") and (folder / d["file"]).exists():
            lines = []
            for i, r in enumerate(_read_csv(folder / d["file"]), start=2):
                r = dict(r)
                r["amount_cents"] = to_cents(r.pop("Amount"), f"{d['file']} line {i}")
                lines.append(r)
            doc["lines"] = lines
        documents[d["id"]] = doc
    review_path = folder / "review.json"
    decisions_path = folder / "decisions.json"
    notes_path = folder / "claude_notes.json"
    return {
        "period": src["period"],
        "client": src["client"],
        "row_cap_default": src.get("row_cap_default", 500),
        "sources": src["sources"],
        "documents": documents,
        "agreement": _read_json(folder / "agreement.json"),
        "mapping": _read_csv(folder / "mapping.csv"),
        "rows": rows,
        "invoice": invoice,
        "draft": _read_draft(folder / "draft_run.json"),
        "review": _read_json(review_path) if review_path.exists() else None,
        "decisions": _read_json(decisions_path) if decisions_path.exists() else [],
        "notes": _read_json(notes_path) if notes_path.exists() else None,
    }


# ---------------------------------------------------------------- the check

def check(bundle: dict, decisions: list | None = None) -> dict:
    decisions = list(bundle.get("decisions") or []) if decisions is None else list(decisions)
    period = bundle["period"]
    agreement = bundle["agreement"]
    currency = agreement["currency"]
    sources = {s["id"]: s for s in bundle["sources"]}
    rows = bundle["rows"]
    exceptions: list[dict] = []
    notices: list[dict] = []
    used = [False] * len(decisions)

    def take(pred):
        for i, d in enumerate(decisions):
            if pred(d):
                used[i] = True
                return d
        return None

    def add(kind, key, title, line, facts, rule, missing, actions, blocking=True, status="open"):
        ex = {"id": f"{kind}:{key}", "kind": kind, "title": title, "line": line, "blocking": blocking,
              "status": status, "facts": facts, "rule": rule, "missing": missing, "actions": actions,
              "resolution": None, "injected": kind in INJECTED_KINDS, "detail": None}
        exceptions.append(ex)
        return ex

    def resolve(ex, text):
        ex["status"] = "resolved"
        ex["resolution"] = text

    in_period = lambda d: period["start"] <= d <= period["end"]

    # rows of the period, by source
    by_source: dict[str, list[dict]] = {}
    for r in rows:
        if in_period(r["Date"]):
            by_source.setdefault(r["Data Source id"], []).append(r)

    # scope and currency: sources that can be summed
    summable = set()
    for sid, s in sources.items():
        srows = by_source.get(sid, [])
        if s.get("expected") and not srows:
            add("incomplete_scope", sid, f"{s['label']}: no rows for the period", None,
                [fact("source", "Expected source", s["label"], "text"), fact("rows", "Rows received", 0, "count")],
                "Every expected source must be present before totals mean anything.",
                f"A row-level pull of {s['label']} for the period.", [])
            continue
        bad = sorted({r["Currency"] for r in srows if r["Currency"] != currency})
        if bad:
            add("mixed_currency", sid, f"{s['label']}: amounts not in {currency}", None,
                [fact("currencies", "Currencies found", ", ".join(bad), "text"),
                 fact("rows", "Rows affected", sum(1 for r in srows if r["Currency"] != currency), "count")],
                "Clause 5.1: amounts are in USD and the agreement provides no conversion, so they are not added.",
                f"The source re-pulled in {currency}, or a signed conversion rule.", [])
            continue
        # duplicates (two reports of one source, or a row pulled twice): the source is not summed
        seen: dict[tuple, int] = {}
        extra = 0
        for r in srows:
            k = (r["Date"], r["Campaign ID"])
            seen[k] = seen.get(k, 0) + 1
            if seen[k] > 1:
                extra += r["cost_cents"]
        dups = sorted(k for k, n in seen.items() if n > 1)
        if dups:
            add("double_counted", sid, f"{s['label']}: the same campaign-day appears more than once", None,
                [fact("keys", "Campaign-days repeated", len(dups), "count"),
                 fact("first", "First repeated day", dups[0][0], "date"),
                 fact("extra", "Amount that would be counted twice", extra, "cents")],
                "One campaign-day is one row. Duplicate campaign-day rows within an input source are blocked: "
                "the source is not summed until it is pulled again.",
                "Keep one report per source and pull again.", [])
            continue
        summable.add(sid)
    for sid in by_source:
        if sid not in sources:
            add("incomplete_scope", sid, f"Rows from an undeclared source: {sid}", None,
                [fact("source", "Data Source id", sid, "text"), fact("rows", "Rows", len(by_source[sid]), "count")],
                "Only declared sources are summed.", "Declare the source or remove its rows.", [])

    # a pull whose row count equals a known default limit may be cut, draft or not
    row_cap = bundle.get("row_cap_default", 500)
    scopes = [("all", "All sources", sum(len(v) for v in by_source.values()))]
    scopes += [(sid, s["label"], len(by_source.get(sid, []))) for sid, s in sources.items()]
    for key, label, n in scopes:
        if row_cap and n == row_cap and not (key != "all" and len(sources) == 1):
            conf = take(lambda d: d.get("action") == "confirm_row_count" and d.get("scope") == key and d.get("rows") == n)
            ex = add("possibly_truncated", key, "Possibly truncated: the pull has exactly the default row limit", None,
                     [fact("scope", "Scope", label, "text"), fact("rows", "Rows received", n, "count"),
                      fact("cap", "Default row limit", row_cap, "count")],
                     "A row count equal to a tool's default limit may mean the table was cut. "
                     "A person confirms the count in the source before the totals are used.",
                     "The period's row count, read in the source itself.",
                     [{"action": "confirm_row_count", "label": "Confirm the row count in the source",
                       "params": {"scope": key, "rows": n}}])
            if conf:
                resolve(ex, "Row count confirmed in the source by a recorded decision.")

    # mapping by stable identifiers, extended by recorded decisions
    line_ids = {l["line"] for l in agreement["lines"]}
    line_label = {l["line"]: l["label"] for l in agreement["lines"]}
    base_map = {(m["Data Source id"], m["Campaign ID"]): m["IO line"] for m in bundle["mapping"]
                if m.get("Client") == bundle["client"]["id"] and m.get("IO line") in line_ids}
    mapping = dict(base_map)
    decided: dict[tuple, str] = {}
    for i, d in enumerate(decisions):
        key = (d.get("source_id"), d.get("campaign_id"))
        if d.get("action") == "map_campaign" and d.get("line") in line_ids and key not in base_map and key not in decided:
            if any(r["Campaign ID"] == key[1] for r in by_source.get(key[0], [])):
                decided[key] = d["line"]
                mapping[key] = d["line"]
                used[i] = True

    line_rows: dict[str, list[dict]] = {l["line"]: [] for l in agreement["lines"]}
    unassigned: list[dict] = []
    for sid in sorted(summable):
        for r in by_source[sid]:
            ln = mapping.get((sid, r["Campaign ID"]))
            (line_rows[ln] if ln in line_rows else unassigned).append(r)

    def total(rs):
        return sum(r["cost_cents"] for r in rs)

    unknown = sorted({(r["Data Source id"], r["Campaign ID"]) for sid in sorted(summable) for r in by_source[sid]
                      if (sid, r["Campaign ID"]) not in base_map})
    for sid, cid in unknown:
        crow = [r for r in by_source[sid] if r["Campaign ID"] == cid]
        ex = add("unassigned", cid, "Campaign not in the mapping table", "unassigned",
                 [fact("campaign_id", "Campaign ID", cid, "text"),
                  fact("campaign_name", "Name in the source", sorted({r["Campaign Name"] for r in crow})[0], "text"),
                  fact("source", "Source", sources[sid]["label"], "text"), fact("rows", "Rows", len(crow), "count"),
                  fact("first_day", "First day", min(r["Date"] for r in crow), "date"),
                  fact("amount", "Amount, kept in the totals", total(crow), "cents")],
                 "Clients are assigned by campaign ID, never by name. An unknown ID stays in the totals under Unassigned.",
                 "Which client and IO line this campaign ID belongs to.",
                 [{"action": "map_campaign", "label": f"Map this campaign ID to the {sources[sid]['label']} line",
                   "params": {"source_id": sid, "campaign_id": cid, "line": sources[sid]["line"]}}])
        if (sid, cid) in decided:
            resolve(ex, f"Mapped to the {line_label[decided[(sid, cid)]]} line by a recorded decision. Its rows moved with it.")

    # sheet lines
    lines: list[dict] = []
    for al in agreement["lines"]:
        sid = al["source_id"]
        ok = sid in summable
        rs = line_rows[al["line"]]
        delivered = total(rs) if ok else None
        lines.append({
            "id": al["line"], "label": al["label"], "kind": "media", "cap_cents": al["cap_cents"],
            "delivered_cents": delivered, "remaining_cents": (al["cap_cents"] - delivered) if ok else None,
            "billable": ok, "amount_cents": delivered, "draft_cents": None,
            "provenance": {"kind": "rows", "source_id": sid, "campaign_ids": sorted({r["Campaign ID"] for r in rs}),
                           "row_count": len(rs)},
            "flags": [],
        })
    line_by_id = {l["id"]: l for l in lines}

    # draft: replay vs what the ad-hoc run summed
    draft = bundle.get("draft")
    draft_discarded = bool(take(lambda d: d.get("action") == "use_row_level")) if draft else False
    if draft:
        media = [dl for dl in draft["lines"] if dl.get("kind") == "media" and dl["line"] in line_by_id]
        cap = draft.get("row_limit") or bundle.get("row_cap_default", 500)
        if not draft_discarded:
            for dl in media:
                line_by_id[dl["line"]]["draft_cents"] = dl["amount_cents"]
        # one scope for the whole comparison: every summed row and the draft's row keys, of the same
        # version, whatever the client mapping says, so a mapping decision cannot move this amount
        keys = set(draft.get("row_keys") or [])
        all_rows = [r for sid in sorted(summable) for r in by_source[sid]]
        missing = [r for r in all_rows if f'{r["Date"]}|{r["Data Source id"]}|{r["Campaign ID"]}' not in keys]
        if draft.get("rows_returned", 0) == cap and missing:
            full = total(all_rows)
            gap = total(missing)
            unmapped = [r for r in missing if (r["Data Source id"], r["Campaign ID"]) not in base_map]
            by_day: dict[str, list[int]] = {}
            for r in missing:
                by_day.setdefault(r["Date"], [0, 0])
                by_day[r["Date"]][0] += 1
                by_day[r["Date"]][1] += r["cost_cents"]
            ex = add("truncated_result", "draft", "The draft was summed from a capped result", None,
                     [fact("draft_rows", "Rows the draft summed", draft["rows_returned"], "count"),
                      fact("cap", "Default row limit of the tool it used", cap, "count"),
                      fact("tool", "Tool", draft.get("tool", "unknown"), "text"),
                      fact("replay_rows", "Rows in the row-level pull", len(all_rows), "count"),
                      fact("missing_rows", "Rows the draft never saw", len(missing), "count"),
                      fact("missing_from", "Missing rows start", min(r["Date"] for r in missing), "date"),
                      fact("missing_to", "Missing rows end", max(r["Date"] for r in missing), "date"),
                      fact("received_total", "Rows the draft saw, summed", full - gap, "cents"),
                      fact("full_total", "All rows, summed", full, "cents"),
                      fact("gap", "Rows the draft never saw, summed", gap, "cents"),
                      fact("missing_unmapped_rows", "Of these, rows of a campaign not in the mapping table", len(unmapped), "count"),
                      fact("missing_unmapped", "Of these, amount of a campaign not in the mapping table", total(unmapped), "cents")],
                     "A row count equal to the tool's default limit means the table may be cut. Totals come from row-level data only.",
                     "A person to retire the draft totals. The row-level replay is already complete.",
                     [{"action": "use_row_level", "label": "Retire the draft totals", "params": {}}])
            ex["detail"] = {"by_day": [{"date": d, "rows": v[0], "cents": v[1]} for d, v in sorted(by_day.items())]}
            if draft_discarded:
                resolve(ex, "Draft totals retired by a recorded decision. Every media line now comes from the row-level replay.")
            for dl in media:
                line_by_id[dl["line"]]["flags"].append(ex["id"])
        else:
            for dl in media:
                ln = line_by_id[dl["line"]]
                if ln["amount_cents"] is not None and dl["amount_cents"] != ln["amount_cents"]:
                    ex = add("draft_mismatch", dl["line"], f"{dl['label']}: draft differs from the replay", dl["line"],
                             [fact("draft", "Draft", dl["amount_cents"], "cents"),
                              fact("replay", "Replayed from rows", ln["amount_cents"], "cents"),
                              fact("diff", "Difference", ln["amount_cents"] - dl["amount_cents"], "cents")],
                             "The billed amount is the replayed amount. A draft that differs is retired, not averaged.",
                             "Retire the draft figure.",
                             [{"action": "use_row_level", "label": "Retire the draft totals", "params": {}}])
                    if draft_discarded:
                        resolve(ex, "Draft figure retired by a recorded decision.")
                    ln["flags"].append(ex["id"])

    # invoices attach by billable activity dates, never by issue date
    attached_invoices = [inv for inv in bundle.get("invoice", [])
                         if in_period(inv["Billable Activity Start Date"]) and in_period(inv["Billable Activity End Date"])]
    gads_line = line_by_id.get("gads")
    gads_known = gads_line is not None and gads_line["amount_cents"] is not None
    gads_campaigns = {cid for (sid, cid), ln in mapping.items() if ln == "gads"}
    memo: list[dict] = []
    # this version reconciles one Google Ads invoice line per month; more is refused, never picked silently
    inv = attached_invoices[0] if len(attached_invoices) == 1 else None
    if len(attached_invoices) > 1:
        add("invoice_scope", "gads", "More than one Google Ads invoice line for the month", "gads",
            [fact("invoices", "Invoice lines for the period", len(attached_invoices), "count"),
             fact("invoice_ids", "Invoice IDs", ", ".join(sorted({i["Invoice ID"] for i in attached_invoices})), "text"),
             fact("invoiced", "Total of those lines", sum(i["total_cents"] for i in attached_invoices), "cents")],
            "This version reconciles one Google Ads invoice line per month. Several lines (account budgets or "
            "invoices) are refused, not summed or picked silently.",
            "The extra invoice lines reconciled by hand, or a controller that handles them.", [])
    credit_lines_draft = [dl for dl in (draft["lines"] if draft else []) if dl.get("kind") == "credit"]
    for dl in credit_lines_draft:
        doc_dec = take(lambda d: d.get("action") == "attach_document" and d.get("document") == "gads-bill-details")
        doc = bundle["documents"].get("gads-bill-details") if doc_dec else None
        doc_lines = (doc or {}).get("lines", [])
        doc_sum = sum(x["amount_cents"] for x in doc_lines)
        months = sorted({x["Original month of service"] for x in doc_lines})
        facts = [fact("draft_credit", "Credit netted in the draft", dl["amount_cents"], "cents")]
        if inv and gads_known:
            facts += [fact("invoice_id", "Invoice", inv["Invoice ID"], "text"),
                      fact("issued", "Issued", inv["Invoice Issue Date"], "date"),
                      fact("activity", "Billable activity", f'{inv["Billable Activity Start Date"]}/{inv["Billable Activity End Date"]}', "text"),
                      fact("invoice_total", "Invoice total", inv["total_cents"], "cents"),
                      fact("delivered", "Delivered in the period, from rows", gads_line["amount_cents"], "cents"),
                      fact("gap", "Invoice minus delivery", inv["total_cents"] - inv["regulatory_cents"] - gads_line["amount_cents"], "cents")]
        facts.append(fact("service_month", "Original month of service",
                          ", ".join(months) if doc_dec and doc_lines else "missing", "text"))
        ex = add("credit_without_period", dl["line"], "A credit was netted without its month of service", dl["line"],
                 facts,
                 "Clause 3.4: a credit belongs to its month of service and is never offset against another month's delivery.",
                 "The bill details line for this credit, with its original month of service.",
                 [{"action": "attach_document", "label": "Attach the bill details", "params": {"document": "gads-bill-details"}}])
        doc_invoices = sorted({x["Invoice ID"] for x in doc_lines})
        doc_campaigns = sorted({x["Campaign ID"] for x in doc_lines})
        same_invoice = bool(inv) and doc_invoices == [inv["Invoice ID"]]
        same_scope = bool(doc_campaigns) and all(c in gads_campaigns for c in doc_campaigns)
        if doc_dec and doc_lines and doc_sum == dl["amount_cents"] and same_invoice and same_scope:
            month = months[0] if len(months) == 1 else None
            if month and not (period["start"][:7] == month):
                resolve(ex, f"Bill details show the credit is for {month}. Removed from this month and listed for {month}.")
                memo.append({"id": dl["line"], "label": f"Credit for {month} service, passed back separately",
                             "amount_cents": dl["amount_cents"], "service_month": month,
                             "provenance": {"kind": "document", "document": "gads-bill-details", "invoice": doc_lines[0]["Invoice ID"]}})
                continue
            if month:
                resolve(ex, "Bill details show the credit is for this month. It stays on this month's sheet.")
            else:
                ex["facts"].append(fact("doc_months", "Months in the bill details", ", ".join(months), "text"))
        elif doc_dec and doc_lines and doc_sum == dl["amount_cents"]:
            ex["facts"].append(fact("doc_invoice", "Invoice on the bill details", ", ".join(doc_invoices), "text"))
            ex["facts"].append(fact("doc_campaign", "Campaign on the bill details", ", ".join(doc_campaigns), "text"))
            ex["missing"] = ("Bill details from the invoice attached to this month"
                             f"{' (' + inv['Invoice ID'] + ')' if inv else ''}, for a campaign on this client's Google Ads line.")
        elif doc_dec:
            ex["facts"].append(fact("doc_sum", "Bill details total", doc_sum, "cents"))
            ex["missing"] = "Bill details that match the netted credit to the cent."
        lines.append({"id": dl["line"], "label": dl["label"], "kind": "credit", "cap_cents": None,
                      "delivered_cents": None, "remaining_cents": None, "billable": True,
                      "amount_cents": dl["amount_cents"], "draft_cents": None,
                      "provenance": {"kind": "draft_line", "line": dl["line"]}, "flags": [ex["id"]]})

    # the invoice residual, always: invoice minus regulatory costs, delivery and the credits on file
    if gads_known and inv:
        credits = sum(dl["amount_cents"] for dl in credit_lines_draft)
        gap = inv["total_cents"] - inv["regulatory_cents"] - gads_line["amount_cents"] - credits
        if gap != 0:
            add("invoice_gap", "gads", "Invoice and delivery differ, with nothing to explain it", "gads",
                [fact("invoice_total", "Invoice total", inv["total_cents"], "cents"),
                 fact("delivered", "Delivered in the period, from rows", gads_line["amount_cents"], "cents"),
                 fact("credits", "Credits listed against this invoice", credits, "cents"),
                 fact("gap", "Gap", gap, "cents")],
                "An invoice gap stays open until a document explains it, credit or not.",
                "The bill details for the gap.", [])

    # fees already inside a cost metric
    for dl in (draft["lines"] if draft else []):
        if dl.get("kind") != "data_fee":
            continue
        included = "licensed data" in agreement.get("cost_metric_includes", {}).get(dl.get("source_id"), [])
        removed = take(lambda d: d.get("action") == "remove_line" and d.get("line") == dl["line"])
        if included:
            ex = add("double_fee", dl["line"], "A data charge already inside the DSP total", dl["line"],
                     [fact("line", "Draft line", dl["label"], "text"),
                      fact("amount", "Amount added on top", dl["amount_cents"], "cents"),
                      fact("metric", "Cost metric billed", "Advertiser Total Cost", "text"),
                      fact("clause", "Agreement clause", "3.2", "text")],
                     "Clause 3.2, read with TTD's advertising terms 1.6 and 1.10: Total Cost is Media Spend plus Fees, and Media Spend includes licensed data.",
                     "Either a clause that allows a separate data charge, or the line removed.",
                     [{"action": "remove_line", "label": "Remove the separate data line", "params": {"line": dl["line"]}}])
            if removed:
                resolve(ex, "Separate data line removed by a recorded decision. Licensed data stays inside the DSP total.")
                continue
            flags = [ex["id"]]
        else:
            if removed:
                continue
            flags = []
        lines.append({"id": dl["line"], "label": dl["label"], "kind": "data_fee", "cap_cents": None,
                      "delivered_cents": None, "remaining_cents": None, "billable": True,
                      "amount_cents": dl["amount_cents"], "draft_cents": None,
                      "provenance": {"kind": "draft_line", "line": dl["line"]}, "flags": flags})

    # IO caps: a human decides, the code never bills or trims the overage
    for al in agreement["lines"]:
        ln = line_by_id[al["line"]]
        if ln["delivered_cents"] is not None and ln["delivered_cents"] > al["cap_cents"]:
            over = ln["delivered_cents"] - al["cap_cents"]

            def defined(d, line=al["line"], over=over):
                return (d.get("action") == "decide_overage" and d.get("line") == line
                        and d.get("choice") in OVERAGE_CHOICES and d.get("amount_cents") == over
                        and (d.get("choice") != "bill_with_approval" or bool(str(d.get("approval_ref") or "").strip())))
            dec = take(defined)
            ex = add("io_overage", al["line"], f"{al['label']}: delivery above the IO cap", al["line"],
                     [fact("cap", "IO cap", al["cap_cents"], "cents"), fact("delivered", "Delivered", ln["delivered_cents"], "cents"),
                      fact("over", "Above the cap", over, "cents")],
                     "Clause 2.1: spend above a cap is billed only with the client's written approval. Until an outcome "
                     "is recorded with its amount, the code neither bills nor trims it, and the sheet stays blocked.",
                     "An outcome recorded by the account lead, with the amount: billed with a written approval "
                     "reference, absorbed by the agency, or billed at the cap. Asking for approval is not an outcome.",
                     [{"action": "decide_overage", "label": OVERAGE_CHOICES[c],
                       "params": dict({"line": al["line"], "choice": c, "amount_cents": over},
                                      **({"approval_ref": ""} if c == "bill_with_approval" else {}))}
                      for c in OVERAGE_CHOICES],
                     status="decision_required")
            if dec:
                c = dec["choice"]
                if c == "bill_with_approval":
                    resolve(ex, f"{OVERAGE_CHOICES[c]} ({str(dec['approval_ref']).strip()}).")
                else:
                    ln["amount_cents"] = al["cap_cents"]
                    resolve(ex, f"{OVERAGE_CHOICES[c]}. The line is billed at its cap.")
                    memo.append({"id": ex["id"], "label": f"{al['label']}, above the IO cap: {OVERAGE_CHOICES[c][0].lower() + OVERAGE_CHOICES[c][1:]}",
                                 "amount_cents": over, "service_month": None,
                                 "provenance": {"kind": "decision", "exception": ex["id"], "choice": c}})
            ln["flags"].append(ex["id"])

    # source changed after review
    review = bundle.get("review")
    current_hashes = {sid: rows_hash(by_source.get(sid, [])) for sid in sources}
    if review:
        for sid, h in sorted(review.get("sources", {}).items()):
            if sid in current_hashes and current_hashes[sid] != h:
                rec = take(lambda d: d.get("action") == "recheck_source" and d.get("source_id") == sid
                           and d.get("rows_hash") == current_hashes[sid])
                ex = add("source_changed", sid, SOURCE_CHANGED, sources[sid]["line"],
                         [fact("source", "Source", sources[sid]["label"], "text"),
                          fact("reviewed_at", "Reviewed", review.get("reviewed_at", ""), "date"),
                          fact("pulled_at", "Pulled again", sources[sid].get("pulled_at", ""), "date"),
                          fact("changed_rows", "Rows that changed", _changed_rows(review, sid, by_source.get(sid, [])), "count"),
                          fact("change", "Change in the source total", _change_amount(review, sid, by_source.get(sid, [])), "cents")],
                         "A figure reviewed on one version of the data is not valid for another.",
                         "A person compares the re-pulled rows and accepts them.",
                         [{"action": "recheck_source", "label": "Recheck and accept the re-pulled rows",
                           "params": {"source_id": sid, "rows_hash": current_hashes[sid]}}])
                ex["detail"] = {"rows": _changed_detail(review, sid, by_source.get(sid, []))}
                if rec:
                    resolve(ex, "Re-pulled rows compared and accepted by a recorded decision.")
                ln = line_by_id.get(sources[sid]["line"])
                if ln:
                    ln["flags"].append(ex["id"])

    # unassigned line: stays in the totals, not billable
    if unassigned:
        lines.append({"id": "unassigned", "label": "Unassigned", "kind": "unassigned", "cap_cents": None,
                      "delivered_cents": total(unassigned), "remaining_cents": None, "billable": False,
                      "amount_cents": total(unassigned), "draft_cents": None,
                      "provenance": {"kind": "rows", "source_id": None,
                                     "campaign_ids": sorted({r["Campaign ID"] for r in unassigned}), "row_count": len(unassigned)},
                      "flags": [e["id"] for e in exceptions if e["kind"] == "unassigned" and e["status"] != "resolved"]})

    # time zones: reported, never corrected
    zones = sorted({(s["label"], s.get("timezone", "unknown")) for s in sources.values()}, key=lambda x: x[0])
    if len({z for _, z in zones}) > 1:
        notices.append({"id": "mixed_timezones", "title": "Sources end the month in different time zones",
                        "facts": [fact(f"tz_{i}", label, z, "text") for i, (label, z) in enumerate(zones)],
                        "text": "Each source is dated in its own time zone and nothing is redistributed between days. "
                                "If one cutoff is needed, ask for The Trade Desk connection to be set to the billing time zone: "
                                "an existing connection's report time zone cannot be changed."})

    # footing
    all_summable_rows = [r for sid in sorted(summable) for r in by_source[sid]]
    delivered_total = total(all_summable_rows)
    lines_delivered = sum(l["delivered_cents"] or 0 for l in lines if l["kind"] in ("media", "unassigned"))
    if lines_delivered != delivered_total:
        raise AssertionError("footing broken: lines do not add up to the rows")
    billable = sum(l["amount_cents"] for l in lines if l["billable"] and l["amount_cents"] is not None)
    fee_rate = agreement["fee"]["rate_basis_points"]
    fee = (billable * fee_rate + 5000) // 10000 if billable >= 0 else -((-billable * fee_rate + 5000) // 10000)
    open_ex = [e for e in exceptions if e["status"] != "resolved" and e["blocking"]]
    if any(e["kind"] == "source_changed" for e in open_ex):
        status = "recheck_required"
    elif open_ex:
        status = "blocked"
    else:
        status = "ready_for_finance_review"
    footing = {"rows_replayed": len(all_summable_rows), "delivered_total_cents": delivered_total,
               "billable_media_cents": billable, "fee_rate_basis_points": fee_rate, "fee_cents": fee,
               "total_to_bill_cents": billable + fee}

    for ex in exceptions:
        ex["fingerprint"] = sha({"kind": ex["kind"], "line": ex["line"],
                                 "facts": [[f["id"], f["value"]] for f in ex["facts"]]})[:16]
    close_fp = sha({"status": status, "exceptions": sorted([e["id"], e["status"]] for e in exceptions),
                    "footing": footing})[:16]

    docs = []
    attached_docs = {d.get("document") for d in decisions if d.get("action") == "attach_document"}
    for did in sorted(bundle["documents"]):
        d = bundle["documents"][did]
        st = d.get("status")
        if did in attached_docs and st == "on_request":
            st = "attached"
        docs.append({"id": did, "label": d["label"], "status": st})

    return {
        "period": period,
        "client": bundle["client"],
        "agreement": {"id": agreement["id"], "title": agreement["title"], "signed": agreement.get("signed", False)},
        "status": status,
        "status_label": STATUS_LABELS[status],
        "lines": lines,
        "memo": memo,
        "footing": footing,
        "exceptions": exceptions,
        "notices": notices,
        "sources": [{"id": sid, "label": s["label"], "timezone": s.get("timezone"), "pulled_at": s.get("pulled_at"),
                     "rows": len(by_source.get(sid, [])), "rows_hash": current_hashes[sid]} for sid, s in sources.items()],
        "documents": docs,
        "unused_decisions": [d for i, d in enumerate(decisions) if not used[i]],
        "fingerprint": close_fp,
    }


def _changed_rows(review: dict, sid: str, rows: list[dict]) -> int:
    before = {(r[0], r[1]): r[2] for r in review.get("rows", {}).get(sid, [])}
    now = {(r["Date"], r["Campaign ID"]): r["cost_cents"] for r in rows}
    return sum(1 for k in set(before) | set(now) if before.get(k) != now.get(k))


def _changed_detail(review: dict, sid: str, rows: list[dict]) -> list[dict]:
    before = {(r[0], r[1]): r[2] for r in review.get("rows", {}).get(sid, [])}
    now = {(r["Date"], r["Campaign ID"]): r["cost_cents"] for r in rows}
    names = {(r["Date"], r["Campaign ID"]): r["Campaign Name"] for r in rows}
    out = []
    for k in sorted(set(before) | set(now)):
        b, a = before.get(k), now.get(k)
        if b != a:
            out.append({"date": k[0], "campaign_id": k[1], "campaign_name": names.get(k, ""),
                        "before_cents": b, "after_cents": a, "diff_cents": (a or 0) - (b or 0)})
    return out


def _change_amount(review: dict, sid: str, rows: list[dict]) -> int:
    before = sum(r[2] for r in review.get("rows", {}).get(sid, []))
    return sum(r["cost_cents"] for r in rows) - before


# ---------------------------------------------------------------- Claude notes

NUMBER_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
                "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
                "twenty", "thirty", "forty", "fifty", "hundred", "thousand", "million", "percent", "half", "dozen",
                "first", "second", "third", "fourth", "fifth", "single", "double", "twice", "once"]
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
PLATFORM_NAMES = ["meta", "facebook", "instagram", "google", "youtube", "trade desk", "ttd", "bombora", "funnel",
                  "linkedin", "tiktok", "reddit", "microsoft", "bing", "dv360"]


# Common words a client's name may carry; banning them would hide every note.
COMMON_WORDS = {"the", "and", "for", "with", "media", "data", "group", "agency", "company", "inc", "llc", "ltd",
                "corp", "corporation", "partners", "digital", "marketing", "global", "international", "holdings",
                "solutions", "services", "studio", "studios", "fictional"}


def forbidden_terms(bundle: dict) -> list[str]:
    terms = set(NUMBER_WORDS + MONTHS + PLATFORM_NAMES)
    terms.update(w.lower() for w in re.findall(r"[A-Za-z]{3,}", bundle["client"]["name"]) if w.lower() not in COMMON_WORDS)
    for r in bundle["rows"]:
        terms.add(r["Campaign Name"].lower())
        terms.add(r["Campaign ID"].lower())
    for s in bundle["sources"]:
        terms.add(s["label"].lower())
    return sorted(terms)


def note_problems(text: str, terms: list[str]) -> list[str]:
    problems = []
    if re.search(r"\d", text):
        problems.append("contains a digit")
    if re.search(r"[$%€£]", text):
        problems.append("contains a currency or percent sign")
    low = text.lower()
    for t in terms:
        if re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", low):
            problems.append(f"names {t!r}")
    return problems


def validate_notes(bundle: dict, result: dict) -> dict:
    """Decide which recorded notes may be shown next to this result. Code-written facts stay beside them."""
    notes = bundle.get("notes") or {}
    terms = forbidden_terms(bundle)
    by_id = {e["id"]: e for e in result["exceptions"]}
    shown, rejected = {}, []
    for n in notes.get("exception_notes", []):
        ex = by_id.get(n.get("exception_id"))
        reasons = []
        if not ex:
            reasons.append("no such exception in this result")
        else:
            if n.get("fingerprint") != ex["fingerprint"]:
                reasons.append("written for other data")
            if ex["status"] == "resolved":
                reasons.append("exception already resolved")
            fact_ids = {f["id"] for f in ex["facts"]}
            cites = n.get("cites") or []
            if not cites or any(c not in fact_ids for c in cites):
                reasons.append("cites facts that are not this exception's")
        for field in ("hypothesis", "question"):
            for p in note_problems(n.get(field, ""), terms):
                reasons.append(f"{field} {p}")
        if reasons:
            rejected.append({"exception_id": n.get("exception_id"), "reasons": reasons})
        elif n["exception_id"] not in shown:
            shown[n["exception_id"]] = n
    close = None
    for c in notes.get("close_notes", []):
        if c.get("fingerprint") == result["fingerprint"] and not note_problems(c.get("text", ""), terms):
            close = c
            break
    return {"exception_notes": shown, "close_note": close, "rejected": rejected}


# ---------------------------------------------------------------- CLI

def render_text(result: dict, notes: dict | None) -> str:
    out = [f"{result['client']['name']}  {result['period']['label']}  {result['agreement']['title']} {result['agreement']['id']}"
           f"{' (unsigned)' if not result['agreement']['signed'] else ''}",
           f"Status: {result['status_label']}", ""]
    for l in result["lines"]:
        cap = fmt(l["cap_cents"]) if l["cap_cents"] is not None else ""
        flag = "  [" + ", ".join(l["flags"]) + "]" if l["flags"] else ""
        out.append(f"  {l['label']:<34}{fmt(l['amount_cents']):>14}  cap {cap:>12}{flag}")
    f = result["footing"]
    out += [f"  {'Rows replayed':<34}{f['rows_replayed']:>14}",
            f"  {'Delivered, all rows':<34}{fmt(f['delivered_total_cents']):>14}",
            f"  {'Billable media':<34}{fmt(f['billable_media_cents']):>14}",
            f"  {'Agency fee':<34}{fmt(f['fee_cents']):>14}",
            f"  {'Total to bill':<34}{fmt(f['total_to_bill_cents']):>14}"]
    for m in result["memo"]:
        out.append(f"  memo: {m['label']}: {fmt(m['amount_cents'])}")
    out.append("")
    for e in result["exceptions"]:
        out.append(f"- {e['id']}  {e['status'].upper()}  {e['title']}")
        for fa in e["facts"]:
            v = fmt(fa["value"]) if fa["unit"] == "cents" else fa["value"]
            out.append(f"    {fa['label']}: {v}")
        d = e.get("detail") or {}
        for x in d.get("by_day", []):
            out.append(f"    never seen, {x['date']}: {x['rows']} rows, {fmt(x['cents'])}")
        for x in d.get("rows", []):
            out.append(f"    changed, {x['date']} {x['campaign_name']}: {fmt(x['before_cents'])} -> {fmt(x['after_cents'])}"
                       f" ({fmt(x['diff_cents'])})")
        out.append(f"    rule: {e['rule']}")
        if e["status"] != "resolved":
            out.append(f"    missing: {e['missing']}")
        else:
            out.append(f"    resolved: {e['resolution']}")
        if notes and e["id"] in notes["exception_notes"]:
            n = notes["exception_notes"][e["id"]]
            out.append(f"    Claude note (Hypothesis, to verify): {n['hypothesis']}")
            out.append(f"    Question: {n['question']}")
    for n in result["notices"]:
        out.append(f"- notice: {n['title']}: " + ", ".join(f"{fa['label']} {fa['value']}" for fa in n["facts"]))
    if result["unused_decisions"]:
        out.append(f"! {len(result['unused_decisions'])} decision(s) matched nothing: {result['unused_decisions']}")
    if notes and notes["rejected"]:
        out.append(f"! {len(notes['rejected'])} recorded note(s) not shown: " +
                   "; ".join(f"{r['exception_id']}: {', '.join(r['reasons'])}" for r in notes["rejected"]))
    return "\n".join(out)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Replay a monthly media actualization from row-level data.")
    p.add_argument("folder", help="folder with sources.json, funnel_rows.csv, agreement.json, mapping.csv")
    p.add_argument("--decisions", help="JSON list of recorded decisions (default: FOLDER/decisions.json)")
    p.add_argument("--json", action="store_true", help="print the result as JSON")
    p.add_argument("--bundle-out", help="also write the normalised inputs as one JSON file (used by the web page)")
    a = p.parse_args(argv)
    try:
        bundle = load_bundle(a.folder)
        decisions = None
        if a.decisions:
            decisions = _read_json(Path(a.decisions))
            if not isinstance(decisions, list):
                raise InputError(f"{a.decisions}: expected a JSON list of decisions")
        result = check(bundle, decisions)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    notes = validate_notes(bundle, result) if bundle.get("notes") else None
    if a.bundle_out:
        Path(a.bundle_out).write_text(canon(bundle))
    if a.json:
        print(json.dumps({"result": result, "notes": notes}, indent=2))
    else:
        print(render_text(result, notes))
    return 0 if result["status"] == "ready_for_finance_review" else 3


if __name__ == "__main__":
    sys.exit(main())
