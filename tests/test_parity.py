"""The page runs web/controller.js. It must return exactly what the Python script returns."""
import copy
import json
import shutil
import subprocess

import check_actualization as ca
import pytest

NODE = shutil.which("node")
RUNNER = ca.Path(__file__).resolve().parent / "js_runner.js"


def py(bundle, decisions):
    b = json.loads(ca.canon(bundle))
    res = ca.check(b, decisions)
    return json.loads(json.dumps({"result": res, "notes": ca.validate_notes(b, res) if b.get("notes") else None}))


def js(tmp_path, bundle, decisions):
    bp = tmp_path / "bundle.json"
    bp.write_text(ca.canon(bundle))
    args = [NODE, str(RUNNER), str(bp)]
    if decisions is not None:
        dp = tmp_path / "decisions.json"
        dp.write_text(json.dumps(decisions))
        args.append(str(dp))
    out = subprocess.run(args, capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def scenarios(v1, v2, all_decisions):
    yield "v1 as pulled", v1, None
    for i in range(len(all_decisions)):
        yield f"v1 decision {i} alone", v1, [all_decisions[i]]
    yield "v1 all", v1, all_decisions
    yield "v1 all reversed", v1, list(reversed(all_decisions))
    yield "v2 as pulled", v2, None
    rec = ca.check(v2)
    p = next(e for e in rec["exceptions"] if e["kind"] == "source_changed")["actions"][0]["params"]
    yield "v2 rechecked", v2, v2["decisions"] + [dict(p, action="recheck_source")]
    b = copy.deepcopy(v1)
    b["rows"].append(copy.deepcopy(b["rows"][5]))
    b["rows"][7]["Currency"] = "EUR"
    yield "duplicate and currency", b, None
    b = copy.deepcopy(v1)
    b["agreement"]["lines"][0]["cap_cents"] = 1500000
    yield "overage", b, all_decisions
    b = copy.deepcopy(v1)
    b["rows"] = [r for r in b["rows"] if r["Data Source id"] != "gads-crv"]
    yield "missing source", b, None
    b = copy.deepcopy(v1)
    b["notes"]["exception_notes"][0]["hypothesis"] = "About $7k is missing."
    yield "tampered note", b, None
    # the counter-examples raised in review, each through both controllers
    yield "truncation after mapping only", v1, [d for d in all_decisions if d["action"] == "map_campaign"]
    b = copy.deepcopy(v1)
    b["invoice"][0]["total_cents"] += 100000
    yield "invoice off by a thousand, credit present", b, all_decisions
    b = copy.deepcopy(v1)
    b["documents"]["gads-bill-details"]["lines"][0]["Invoice ID"] = "GA-INV-0000001"
    yield "bill details from another invoice", b, all_decisions
    b = copy.deepcopy(v1)
    b["documents"]["gads-bill-details"]["lines"][0]["Campaign ID"] = "99999999"
    yield "bill details for another campaign", b, all_decisions
    b = copy.deepcopy(v1)
    b["invoice"].append(dict(b["invoice"][0], **{"Invoice ID": "GA-INV-5530178", "total_cents": 1000000}))
    yield "second invoice line", b, all_decisions
    b = copy.deepcopy(v1)
    b["invoice"][0]["regulatory_cents"] = 1200
    yield "regulatory costs", b, None
    b = copy.deepcopy(v1)
    b["agreement"]["lines"][0]["cap_cents"] = 1500000
    over = ca.check(b, all_decisions)
    amount = next(f["value"] for e in over["exceptions"] if e["kind"] == "io_overage" for f in e["facts"] if f["id"] == "over")
    for extra in ({"choice": "seek client approval"}, {}, {"choice": "bill_with_approval", "amount_cents": amount, "approval_ref": " "},
                  {"choice": "absorb", "amount_cents": amount}, {"choice": "cap", "amount_cents": amount},
                  {"choice": "absorb", "amount_cents": amount + 1},
                  {"choice": "bill_with_approval", "amount_cents": amount, "approval_ref": "email, 3 Dec"}):
        yield f"overage {extra}", b, all_decisions + [dict({"action": "decide_overage", "line": "meta"}, **extra)]
    b = copy.deepcopy(v1)
    b["rows"].append(copy.deepcopy(next(r for r in b["rows"] if r["Data Source id"] == "ttd-crv")))
    yield "duplicated campaign-day", b, all_decisions
    b = copy.deepcopy(v1)
    b["draft"] = None
    b["rows"] = b["rows"][:500]
    yield "pull of exactly the limit, no draft", b, None
    yield "pull of exactly the limit, confirmed", b, [{"action": "confirm_row_count", "scope": "all", "rows": 500}]
    b = copy.deepcopy(v1)
    b["client"]["name"] = "The North Media Group"
    yield "client name with common words", b, None
    b = copy.deepcopy(b)
    b["notes"]["exception_notes"][2]["question"] = "Did North sign off on the data line?"
    yield "note naming the client", b, None


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_js_and_python_agree_on_every_scenario(v1, v2, all_decisions, tmp_path):
    n = 0
    for name, bundle, decisions in scenarios(v1, v2, all_decisions):
        assert js(tmp_path, bundle, decisions) == py(bundle, decisions), name
        n += 1
    assert n >= 30
