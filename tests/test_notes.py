"""Replay plausible wrong notes against the validator. Each must be hidden."""
import copy

import check_actualization as ca
import pytest


def shown(bundle, decisions=None):
    res = ca.check(bundle, decisions)
    return res, ca.validate_notes(bundle, res)


def test_recorded_notes_are_shown_as_pulled(v1, v2):
    _, n1 = shown(v1)
    assert len(n1["exception_notes"]) == 4 and n1["close_note"] and not n1["rejected"]
    _, n2 = shown(v2)
    assert list(n2["exception_notes"]) == ["source_changed:meta-crv"] and n2["close_note"]


def _tamper(bundle, eid, **changes):
    for n in bundle["notes"]["exception_notes"]:
        if n["exception_id"] == eid:
            n.update(changes)
    return bundle


BAD = [
    ("a dollar figure", {"hypothesis": "The gap is about $7k at month end."}),
    ("a digit", {"hypothesis": "The draft stopped at 500 rows."}),
    ("a number word", {"hypothesis": "Four days of rows were never summed."}),
    ("a month name", {"hypothesis": "The rows from late November were never summed."}),
    ("a platform name", {"hypothesis": "The Meta rows at month end were never summed."}),
    ("a campaign name", {"question": "Was CRV_GADS_Search_Brand part of the draft?"}),
    ("a campaign id", {"question": "Is 23851044299 in the draft?"}),
    ("the client's name", {"question": "Did Corvane approve the draft?"}),
    ("a percent", {"hypothesis": "Most of the gap, maybe ninety %, sits at month end."}),
]


@pytest.mark.parametrize("label,change", BAD, ids=[b[0] for b in BAD])
def test_note_with_forbidden_content_is_hidden(v1, label, change):
    _tamper(v1, "truncated_result:draft", **change)
    _, n = shown(v1)
    assert "truncated_result:draft" not in n["exception_notes"]
    assert any(r["exception_id"] == "truncated_result:draft" for r in n["rejected"])


def test_reason_lent_to_the_wrong_exception_is_hidden(v1):
    notes = v1["notes"]["exception_notes"]
    a = next(n for n in notes if n["exception_id"] == "double_fee:ttd-data")
    b = next(n for n in notes if n["exception_id"] == "unassigned:23851044299")
    a["hypothesis"], b["hypothesis"] = b["hypothesis"], a["hypothesis"]
    a["exception_id"], b["exception_id"] = b["exception_id"], a["exception_id"]
    _, n = shown(v1)
    assert "double_fee:ttd-data" not in n["exception_notes"]
    assert "unassigned:23851044299" not in n["exception_notes"]


def test_citing_another_exceptions_fact_is_hidden(v1):
    _tamper(v1, "double_fee:ttd-data", cites=["line", "gap"])
    _, n = shown(v1)
    assert "double_fee:ttd-data" not in n["exception_notes"]


def test_note_without_citations_is_hidden(v1):
    _tamper(v1, "double_fee:ttd-data", cites=[])
    _, n = shown(v1)
    assert "double_fee:ttd-data" not in n["exception_notes"]


def test_one_cent_change_in_the_data_hides_the_note(v1):
    r = next(r for r in v1["rows"] if r["Campaign ID"] == "23851044299")
    r["cost_cents"] += 1
    _, n = shown(v1)
    assert "unassigned:23851044299" not in n["exception_notes"]
    assert "truncated_result:draft" not in n["exception_notes"]  # its totals cover every row
    assert "double_fee:ttd-data" in n["exception_notes"]  # its facts did not move
    assert n["close_note"] is None


def test_renaming_a_campaign_hides_only_the_notes_that_cite_its_name(v1):
    for r in v1["rows"]:
        if r["Campaign ID"] == "23851044299":
            r["Campaign Name"] = "crv-meta-q4-promo"
    _, n = shown(v1)
    assert "unassigned:23851044299" not in n["exception_notes"]
    assert "truncated_result:draft" in n["exception_notes"]


def test_two_decisions_merged_into_one_state_get_no_close_note(v1, all_decisions):
    _, n = shown(v1, all_decisions[:2])
    assert n["close_note"] is None


def test_notes_of_resolved_exceptions_are_not_shown(v1, all_decisions):
    _, n = shown(v1, all_decisions)
    assert n["exception_notes"] == {}
    assert n["close_note"]["state"] == "every exception closed"


def test_note_from_v1_does_not_show_on_v2(v1, v2):
    v2["notes"]["exception_notes"].extend(copy.deepcopy(v1["notes"]["exception_notes"]))
    res, n = shown(v2)
    assert list(n["exception_notes"]) == ["source_changed:meta-crv"]
