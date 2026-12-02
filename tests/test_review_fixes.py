"""Counter-examples raised in review, each replayed against the controller.

Every test here failed on the previous version of the controller.
"""
import copy
import itertools

import check_actualization as ca
import pytest


def ex_of(res, kind):
    found = [e for e in res["exceptions"] if e["kind"] == kind]
    assert found, f"no {kind} in {sorted(e['kind'] for e in res['exceptions'])}"
    return found[0]


def fv(ex, fid):
    return next(f["value"] for f in ex["facts"] if f["id"] == fid)


def line(res, lid):
    return next((l for l in res["lines"] if l["id"] == lid), None)


def missing_rows(bundle):
    keys = set(bundle["draft"]["row_keys"])
    return [r for r in bundle["rows"] if f'{r["Date"]}|{r["Data Source id"]}|{r["Campaign ID"]}' not in keys]


# ---- 1. the truncation keeps one scope, whatever is decided

def test_truncation_gap_is_the_sum_of_the_missing_rows(v1):
    ex = ex_of(ca.check(v1), "truncated_result")
    missing = missing_rows(v1)
    assert fv(ex, "missing_rows") == len(missing) == 83
    assert fv(ex, "gap") == sum(r["cost_cents"] for r in missing) == 733928
    assert fv(ex, "received_total") == 4792907 and fv(ex, "full_total") == 5526835
    assert fv(ex, "received_total") + fv(ex, "gap") == fv(ex, "full_total")
    # the overlap with the unmapped campaign is shown, never added
    assert fv(ex, "missing_unmapped") == 16430 and fv(ex, "missing_unmapped_rows") == 4
    assert sum(d["cents"] for d in ex["detail"]["by_day"]) == fv(ex, "gap")
    assert sum(d["rows"] for d in ex["detail"]["by_day"]) == fv(ex, "missing_rows")


def test_truncation_gap_does_not_move_with_any_decision(v1, all_decisions):
    base = fv(ex_of(ca.check(v1), "truncated_result"), "gap")
    for k in range(len(all_decisions) + 1):
        for subset in itertools.combinations(all_decisions, k):
            ex = ex_of(ca.check(v1, list(subset)), "truncated_result")
            assert fv(ex, "gap") == base
            assert sum(d["cents"] for d in ex["detail"]["by_day"]) == base


def test_a_capped_draft_that_saw_every_row_is_not_called_truncated(v1):
    keys = set(v1["draft"]["row_keys"])
    v1["rows"] = [r for r in v1["rows"] if f'{r["Date"]}|{r["Data Source id"]}|{r["Campaign ID"]}' in keys]
    res = ca.check(v1)
    assert "truncated_result" not in [e["kind"] for e in res["exceptions"]]
    # but a pull of exactly the default limit is itself suspicious
    assert ex_of(res, "possibly_truncated")["status"] == "open"


# ---- 2. the invoice residual is always computed

def test_invoice_off_by_a_thousand_dollars_with_a_credit_stays_blocked(v1, all_decisions):
    v1["invoice"][0]["total_cents"] += 100000
    res = ca.check(v1, all_decisions)
    ex = ex_of(res, "invoice_gap")
    assert fv(ex, "gap") == 100000 and ex["status"] == "open"
    assert res["status"] == "blocked"


def test_the_sample_invoice_leaves_no_residual(v1, all_decisions):
    for d in (None, all_decisions):
        assert "invoice_gap" not in [e["kind"] for e in ca.check(v1, d)["exceptions"]]


def test_bill_details_from_another_invoice_do_not_close_the_credit(v1):
    doc = v1["documents"]["gads-bill-details"]["lines"][0]
    doc["Invoice ID"] = "GA-INV-0000001"
    res = ca.check(v1, [{"action": "attach_document", "document": "gads-bill-details"}])
    ex = ex_of(res, "credit_without_period")
    assert ex["status"] == "open" and fv(ex, "doc_invoice") == "GA-INV-0000001"
    assert res["memo"] == []


def test_bill_details_for_a_campaign_outside_the_line_do_not_close_the_credit(v1):
    v1["documents"]["gads-bill-details"]["lines"][0]["Campaign ID"] = "99999999"
    res = ca.check(v1, [{"action": "attach_document", "document": "gads-bill-details"}])
    assert ex_of(res, "credit_without_period")["status"] == "open"


def test_a_second_invoice_line_is_refused_not_ignored(v1, all_decisions):
    extra = dict(v1["invoice"][0], **{"Invoice ID": "GA-INV-5530178", "Account Budget": "Second budget"})
    extra["total_cents"] = 1000000
    v1["invoice"].append(extra)
    res = ca.check(v1, all_decisions)
    ex = ex_of(res, "invoice_scope")
    assert fv(ex, "invoices") == 2 and ex["status"] == "open"
    assert res["status"] == "blocked"


def test_regulatory_costs_are_taken_out_of_the_credit_gap(v1):
    v1["invoice"][0]["regulatory_cents"] = 1200
    v1["invoice"][0]["total_cents"] += 1200
    ex = ex_of(ca.check(v1), "credit_without_period")
    assert fv(ex, "gap") == -41237
    assert "invoice_gap" not in [e["kind"] for e in ca.check(v1)["exceptions"]]


# ---- 3. an IO overage closes only on a defined outcome, with its amount

@pytest.fixture
def over(v1, all_decisions):
    v1["agreement"]["lines"][0]["cap_cents"] = 1500000
    res = ca.check(v1, all_decisions)
    return v1, all_decisions, res, fv(ex_of(res, "io_overage"), "over")


@pytest.mark.parametrize("dec", [
    {"choice": "seek client approval"},
    {},
    {"choice": "bill_with_approval"},
    {"choice": "bill_with_approval", "approval_ref": ""},
    {"choice": "absorb", "amount_cents": 1},
])
def test_an_overage_without_a_defined_outcome_stays_open(over, dec):
    v1, decs, res, amount = over
    d = dict({"action": "decide_overage", "line": "meta"}, **dec)
    out = ca.check(v1, decs + [d])
    assert ex_of(out, "io_overage")["status"] == "decision_required"
    assert out["status"] == "blocked" and out["unused_decisions"] == [d]


@pytest.mark.parametrize("choice", ["absorb", "cap"])
def test_absorbed_or_capped_overage_leaves_the_billable_base(over, choice):
    v1, decs, res, amount = over
    out = ca.check(v1, decs + [{"action": "decide_overage", "line": "meta", "choice": choice, "amount_cents": amount}])
    assert ex_of(out, "io_overage")["status"] == "resolved" and out["status"] == "ready_for_finance_review"
    assert line(out, "meta")["amount_cents"] == 1500000
    assert out["footing"]["billable_media_cents"] == res["footing"]["billable_media_cents"] - amount
    assert out["footing"]["delivered_total_cents"] == res["footing"]["delivered_total_cents"]
    memo = next(m for m in out["memo"] if m["id"] == "io_overage:meta")
    assert memo["amount_cents"] == amount and memo["provenance"]["kind"] == "decision"


def test_overage_billed_with_a_written_approval_reference(over):
    v1, decs, res, amount = over
    out = ca.check(v1, decs + [{"action": "decide_overage", "line": "meta", "choice": "bill_with_approval",
                                 "amount_cents": amount, "approval_ref": "email from the client, 3 Dec"}])
    assert ex_of(out, "io_overage")["status"] == "resolved"
    assert out["footing"]["billable_media_cents"] == res["footing"]["billable_media_cents"]
    assert "email from the client, 3 Dec" in ex_of(out, "io_overage")["resolution"]


# ---- 4. a repeated campaign-day is never added

def test_a_duplicated_campaign_day_is_not_summed(v1):
    before = ca.check(v1)
    dup = copy.deepcopy(next(r for r in v1["rows"] if r["Data Source id"] == "ttd-crv"))
    v1["rows"].append(dup)
    res = ca.check(v1)
    assert line(res, "ttd")["amount_cents"] is None
    assert res["footing"]["delivered_total_cents"] == before["footing"]["delivered_total_cents"] - line(before, "ttd")["amount_cents"]
    assert res["status"] == "blocked"


# ---- 5. a pull of exactly the default limit is flagged even without a draft

def test_pull_of_exactly_the_default_limit_without_a_draft(v1):
    v1["draft"] = None
    v1["rows"] = v1["rows"][:500]
    res = ca.check(v1)
    ex = ex_of(res, "possibly_truncated")
    assert ex["title"].startswith("Possibly truncated") and fv(ex, "rows") == 500
    assert res["status"] == "blocked"
    params = ex["actions"][0]["params"]
    ok = ca.check(v1, [dict(params, action="confirm_row_count")])
    assert ex_of(ok, "possibly_truncated")["status"] == "resolved"
    stale = ca.check(v1, [dict(params, action="confirm_row_count", rows=499)])
    assert ex_of(stale, "possibly_truncated")["status"] == "open"


def test_a_source_of_exactly_the_default_limit_is_flagged(v1):
    v1["draft"] = None
    meta = [r for r in v1["rows"] if r["Data Source id"] == "meta-crv"]
    others = [r for r in v1["rows"] if r["Data Source id"] != "meta-crv"]
    while len(meta) < 500:
        r = copy.deepcopy(meta[len(meta) % 30])
        r["Campaign ID"] = f"filler-{len(meta)}"
        meta.append(r)
    v1["rows"] = meta + others
    ex = ex_of(ca.check(v1), "possibly_truncated")
    assert ex["id"] == "possibly_truncated:meta-crv"


# ---- 6. common words of a client's name do not hide every note

def test_common_words_in_a_client_name_are_not_forbidden(v1):
    v1["client"]["name"] = "The North Media Group"
    terms = ca.forbidden_terms(v1)
    assert "north" in terms
    assert not {"the", "media", "data", "group", "and", "co"} & set(terms)
    n = ca.validate_notes(v1, ca.check(v1))
    assert len(n["exception_notes"]) == 4
    for note in v1["notes"]["exception_notes"]:
        if note["exception_id"] == "double_fee:ttd-data":
            note["question"] = "Did North sign off on the data line?"
    n = ca.validate_notes(v1, ca.check(v1))
    assert "double_fee:ttd-data" not in n["exception_notes"]


# ---- wording and detail the page shows

def test_mapping_resolution_names_the_line_not_its_id(v1):
    res = ca.check(v1, [{"action": "map_campaign", "source_id": "meta-crv", "campaign_id": "23851044299", "line": "meta"}])
    assert ex_of(res, "unassigned")["resolution"].startswith("Mapped to the Meta Ads line")


def test_truncation_action_retires_the_draft(v1):
    ex = ex_of(ca.check(v1), "truncated_result")
    assert ex["actions"][0]["label"] == "Retire the draft totals"


def test_source_change_lists_each_changed_row_before_and_after(v2):
    ex = ex_of(ca.check(v2), "source_changed")
    rows = ex["detail"]["rows"]
    assert len(rows) == fv(ex, "changed_rows")
    assert sum(r["after_cents"] - r["before_cents"] for r in rows) == fv(ex, "change")
    for r in rows:
        assert r["diff_cents"] == r["after_cents"] - r["before_cents"]
        assert 0 < r["diff_cents"] <= r["before_cents"] * 6 // 100  # a late revision of a few percent
