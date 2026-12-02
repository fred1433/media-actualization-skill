"""Tests that try to break the controller. Each business rule has at least one."""
import copy

import check_actualization as ca
import pytest


def kinds(res, status=None):
    return sorted(e["kind"] for e in res["exceptions"] if status is None or e["status"] == status)


def ex_of(res, kind):
    found = [e for e in res["exceptions"] if e["kind"] == kind]
    assert found, f"no {kind} in {kinds(res)}"
    return found[0]


def fv(ex, fid):
    return next(f["value"] for f in ex["facts"] if f["id"] == fid)


def line(res, lid):
    return next((l for l in res["lines"] if l["id"] == lid), None)


# ---- the November example as pulled on the first business day

def test_v1_is_blocked_by_exactly_the_four_injected_exceptions(v1):
    res = ca.check(v1)
    assert res["status"] == "blocked"
    assert kinds(res, "open") == ["credit_without_period", "double_fee", "truncated_result", "unassigned"]
    assert all(e["injected"] for e in res["exceptions"])


def test_truncation_is_seen_and_located(v1):
    ex = ex_of(ca.check(v1), "truncated_result")
    assert fv(ex, "draft_rows") == 500 == fv(ex, "cap")
    assert fv(ex, "replay_rows") == len(v1["rows"])
    assert fv(ex, "missing_rows") == len(v1["rows"]) - 500
    assert fv(ex, "missing_to") == "2026-11-30"
    assert fv(ex, "gap") == fv(ex, "full_total") - fv(ex, "received_total") > 0


def test_a_capped_draft_whose_totals_happen_to_match_is_still_cut(v1):
    res0 = ca.check(v1)
    for dl in v1["draft"]["lines"]:
        l = line(res0, dl["line"])
        if dl["kind"] == "media":
            dl["amount_cents"] = l["amount_cents"]
    assert "truncated_result" in kinds(ca.check(v1))


def test_all_decisions_make_it_ready_and_amounts_add_up(v1, all_decisions):
    res = ca.check(v1, all_decisions)
    assert res["status"] == "ready_for_finance_review"
    assert res["status_label"] == "Ready for finance review"
    f = res["footing"]
    media = sum(l["amount_cents"] for l in res["lines"] if l["kind"] == "media")
    assert f["billable_media_cents"] == media == f["delivered_total_cents"] == sum(r["cost_cents"] for r in v1["rows"])
    assert f["fee_cents"] == (media * 1000 + 5000) // 10000
    assert f["total_to_bill_cents"] == media + f["fee_cents"]
    assert line(res, "ttd-data") is None and line(res, "gads-credit") is None and line(res, "unassigned") is None
    assert res["memo"][0]["service_month"] == "2026-10" and res["memo"][0]["amount_cents"] == -41237
    assert res["unused_decisions"] == []


def test_decision_order_does_not_change_the_result(v1, all_decisions):
    a = ca.check(v1, all_decisions)
    b = ca.check(v1, list(reversed(all_decisions)))
    assert a["fingerprint"] == b["fingerprint"] and a["footing"] == b["footing"]


@pytest.mark.parametrize("skip", range(4))
def test_any_missing_decision_keeps_it_blocked(v1, all_decisions, skip):
    partial = [d for i, d in enumerate(all_decisions) if i != skip]
    assert ca.check(v1, partial)["status"] == "blocked"


# ---- Claude explains, it never closes (R1)

def test_a_claude_note_never_closes_an_exception(v1):
    res = ca.check(v1)
    notes = ca.validate_notes(v1, res)
    assert len(notes["exception_notes"]) == 4
    assert all(res_e["status"] == "open" for res_e in res["exceptions"])
    assert res["status"] == "blocked"
    v1_without = copy.deepcopy(v1)
    v1_without["notes"] = None
    assert ca.check(v1_without)["fingerprint"] == res["fingerprint"]


# ---- rules, one test each

def test_total_off_by_three_cents_is_caught(v1):
    v1["draft"]["rows_returned"] = 583
    res0 = ca.check(v1)
    for dl in v1["draft"]["lines"]:
        if dl["kind"] == "media":
            dl["amount_cents"] = line(res0, dl["line"])["amount_cents"]
    v1["draft"]["lines"][0]["amount_cents"] -= 3
    ex = ex_of(ca.check(v1), "draft_mismatch")
    assert ex["line"] == "meta" and fv(ex, "diff") == 3


def test_renamed_campaign_keeps_its_client(v1):
    before = ca.check(v1)
    for r in v1["rows"]:
        if r["Campaign ID"] == "19020312" and r["Date"] >= "2026-11-15":
            r["Campaign Name"] = "ZT search - renamed by hand"
    after = ca.check(v1)
    assert line(after, "gads")["amount_cents"] == line(before, "gads")["amount_cents"]
    assert kinds(after) == kinds(before)


def test_unknown_campaign_stays_in_totals_under_unassigned(v1):
    res = ca.check(v1)
    un = line(res, "unassigned")
    assert un and not un["billable"]
    assert res["footing"]["delivered_total_cents"] == sum(r["cost_cents"] for r in v1["rows"])
    assert res["footing"]["delivered_total_cents"] - un["amount_cents"] == sum(
        l["amount_cents"] for l in res["lines"] if l["kind"] == "media")


def test_mapping_a_campaign_moves_its_rows_to_the_line(v1):
    before = ca.check(v1)
    un = line(before, "unassigned")["amount_cents"]
    after = ca.check(v1, [{"action": "map_campaign", "source_id": "meta-crv", "campaign_id": "23851044299", "line": "meta"}])
    assert line(after, "meta")["amount_cents"] == line(before, "meta")["amount_cents"] + un
    assert ex_of(after, "unassigned")["status"] == "resolved"


def test_mapping_an_id_that_has_no_rows_does_nothing(v1):
    res = ca.check(v1, [{"action": "map_campaign", "source_id": "meta-crv", "campaign_id": "000", "line": "meta"}])
    assert ex_of(res, "unassigned")["status"] == "open"
    assert len(res["unused_decisions"]) == 1


def test_duplicated_row_is_double_counted(v1):
    dup = copy.deepcopy(next(r for r in v1["rows"] if r["Data Source id"] == "ttd-crv"))
    v1["rows"].append(dup)
    ex = ex_of(ca.check(v1), "double_counted")
    assert fv(ex, "extra") == dup["cost_cents"] and fv(ex, "keys") == 1


def test_same_source_from_two_reports_is_double_counted(v1):
    extra = [copy.deepcopy(r) for r in v1["rows"] if r["Data Source id"] == "gads-crv"]
    v1["rows"].extend(extra)
    ex = ex_of(ca.check(v1), "double_counted")
    assert fv(ex, "extra") == sum(r["cost_cents"] for r in extra)
    assert ca.check(v1)["status"] == "blocked"


def test_mixed_currency_is_refused_not_converted(v1, all_decisions):
    for r in v1["rows"]:
        if r["Data Source id"] == "ttd-crv" and r["Date"] == "2026-11-03":
            r["Currency"] = "EUR"
    res = ca.check(v1, all_decisions)
    assert "mixed_currency" in kinds(res, "open")
    assert line(res, "ttd")["amount_cents"] is None
    assert res["status"] == "blocked"


def test_missing_account_is_incomplete_scope_even_if_sums_are_right(v1, all_decisions):
    v1["rows"] = [r for r in v1["rows"] if r["Data Source id"] != "ttd-crv"]
    v1["draft"]["lines"] = [dl for dl in v1["draft"]["lines"] if dl["line"] not in ("ttd", "ttd-data")]
    res = ca.check(v1, [d for d in all_decisions if d["action"] != "remove_line"])
    assert "incomplete_scope" in kinds(res, "open")
    assert res["status"] == "blocked"


def test_time_zones_are_flagged_never_corrected(v1, all_decisions):
    res = ca.check(v1, all_decisions)
    assert [n["id"] for n in res["notices"]] == ["mixed_timezones"]
    for s in v1["sources"]:
        s["timezone"] = "America/New_York"
    same = ca.check(v1, all_decisions)
    assert same["notices"] == []
    assert same["footing"] == res["footing"] and same["status"] == res["status"]


def test_fee_already_in_total_raises_double_fee_and_is_not_billed_twice_once_removed(v1):
    res = ca.check(v1)
    assert line(res, "ttd-data")["amount_cents"] == 118000
    removed = ca.check(v1, [{"action": "remove_line", "line": "ttd-data"}])
    assert line(removed, "ttd-data") is None
    assert removed["footing"]["billable_media_cents"] == res["footing"]["billable_media_cents"] - 118000


def test_a_data_line_the_agreement_allows_is_billed_without_exception(v1):
    v1["agreement"]["cost_metric_includes"] = {}
    res = ca.check(v1)
    assert "double_fee" not in kinds(res)
    assert line(res, "ttd-data")["billable"]


def test_invoice_attaches_by_activity_dates_not_issue_date(v1):
    inv = v1["invoice"][0]
    assert inv["Invoice Issue Date"] == "2026-12-01"
    ex = ex_of(ca.check(v1), "credit_without_period")
    assert fv(ex, "invoice_id") == inv["Invoice ID"]
    inv["Billable Activity Start Date"], inv["Billable Activity End Date"] = "2026-10-01", "2026-10-31"
    inv["Invoice Issue Date"] = "2026-11-02"
    ex = ex_of(ca.check(v1), "credit_without_period")
    assert "invoice_id" not in [f["id"] for f in ex["facts"]]


def test_invoice_gap_without_credit_line_stays_open(v1):
    v1["draft"]["lines"] = [dl for dl in v1["draft"]["lines"] if dl["kind"] != "credit"]
    ex = ex_of(ca.check(v1), "invoice_gap")
    assert fv(ex, "gap") == -41237 and ex["status"] == "open"


def test_credit_needs_matching_document(v1):
    v1["documents"]["gads-bill-details"]["lines"][0]["amount_cents"] = -41000
    res = ca.check(v1, [{"action": "attach_document", "document": "gads-bill-details"}])
    ex = ex_of(res, "credit_without_period")
    assert ex["status"] == "open" and fv(ex, "doc_sum") == -41000


def test_credit_for_this_month_stays_on_this_month(v1):
    v1["documents"]["gads-bill-details"]["lines"][0]["Original month of service"] = "2026-11"
    res = ca.check(v1, [{"action": "attach_document", "document": "gads-bill-details"}])
    assert ex_of(res, "credit_without_period")["status"] == "resolved"
    assert line(res, "gads-credit")["amount_cents"] == -41237 and res["memo"] == []


def test_io_overage_needs_a_decision_and_is_neither_billed_nor_trimmed_silently(v1, all_decisions):
    v1["agreement"]["lines"][0]["cap_cents"] = 1500000
    res = ca.check(v1, all_decisions)
    ex = ex_of(res, "io_overage")
    assert ex["status"] == "decision_required" and res["status"] == "blocked"
    assert line(res, "meta")["amount_cents"] > 1500000
    asked = ca.check(v1, all_decisions + [{"action": "decide_overage", "line": "meta", "choice": "seek client approval"}])
    assert ex_of(asked, "io_overage")["status"] == "decision_required" and asked["status"] == "blocked"
    assert asked["footing"] == res["footing"]


def test_source_modified_after_review_requires_recheck(v2):
    res = ca.check(v2)
    ex = ex_of(res, "source_changed")
    assert ex["title"] == "Source updated after review. Recheck required."
    assert res["status"] == "recheck_required"
    before = {(d, c): v for d, c, v in v2["review"]["rows"]["meta-crv"]}
    now = {(r["Date"], r["Campaign ID"]): r["cost_cents"] for r in v2["rows"] if r["Data Source id"] == "meta-crv"}
    assert fv(ex, "changed_rows") == sum(1 for k in now if now[k] != before.get(k)) == 4
    assert fv(ex, "change") == sum(now.values()) - sum(before.values()) > 0
    stale = ca.check(v2, v2["decisions"] + [{"action": "recheck_source", "source_id": "meta-crv", "rows_hash": "0" * 64}])
    assert stale["status"] == "recheck_required"
    ok = ca.check(v2, v2["decisions"] + [dict(ex["actions"][0]["params"], action="recheck_source")])
    assert ok["status"] == "ready_for_finance_review"


def test_unchanged_source_after_review_passes(v1, all_decisions):
    rev = {"reviewed_at": "2026-12-01T16:40:00Z", "sources": {}, "rows": {}}
    for sid in {r["Data Source id"] for r in v1["rows"]}:
        rs = [r for r in v1["rows"] if r["Data Source id"] == sid]
        rev["sources"][sid] = ca.rows_hash(rs)
    v1["review"] = rev
    assert ca.check(v1, all_decisions)["status"] == "ready_for_finance_review"


def test_rows_outside_the_period_are_ignored(v1, all_decisions):
    base = ca.check(v1, all_decisions)
    stray = copy.deepcopy(v1["rows"][0])
    stray["Date"] = "2026-12-01"
    v1["rows"].append(stray)
    assert ca.check(v1, all_decisions)["footing"] == base["footing"]


def test_every_amount_has_provenance(v1, all_decisions):
    for res in (ca.check(v1), ca.check(v1, all_decisions)):
        for l in res["lines"]:
            p = l["provenance"]
            assert p and p["kind"] in ("rows", "draft_line", "document")
            if p["kind"] == "rows" and l["amount_cents"] is not None:
                ids = set(p["campaign_ids"])
                rs = [r for r in v1["rows"] if r["Campaign ID"] in ids and (p["source_id"] in (None, r["Data Source id"]))]
                assert len(rs) == p["row_count"] and sum(r["cost_cents"] for r in rs) == l["amount_cents"]
        for m in res["memo"]:
            assert m["provenance"]["kind"] == "document"


def test_bad_amount_is_an_input_error(tmp_path):
    import shutil
    src = ca.Path(__file__).resolve().parents[1] / "media-actualization" / "examples" / "november-v1"
    dst = tmp_path / "bad"
    shutil.copytree(src, dst)
    text = (dst / "funnel_rows.csv").read_text().splitlines()
    parts = text[1].split(",")
    parts[-1] = "12.345"
    text[1] = ",".join(parts)
    (dst / "funnel_rows.csv").write_text("\n".join(text) + "\n")
    with pytest.raises(ca.InputError):
        ca.load_bundle(dst)
