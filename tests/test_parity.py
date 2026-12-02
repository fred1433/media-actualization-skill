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


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_js_and_python_agree_on_every_scenario(v1, v2, all_decisions, tmp_path):
    n = 0
    for name, bundle, decisions in scenarios(v1, v2, all_decisions):
        assert js(tmp_path, bundle, decisions) == py(bundle, decisions), name
        n += 1
    assert n >= 12
