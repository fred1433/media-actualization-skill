"""Run every command the README shows, including wrong ones."""
import json
import subprocess
import sys

import check_actualization as ca

ROOT = ca.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "media-actualization" / "scripts" / "check_actualization.py"
EX = ROOT / "media-actualization" / "examples"


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True)


def test_v1_blocked_exit_3():
    p = run(EX / "november-v1")
    assert p.returncode == 3 and "Status: Blocked" in p.stdout
    assert "Claude note (Hypothesis, to verify)" in p.stdout


def test_v1_with_all_decisions_exit_0():
    p = run(EX / "november-v1", "--decisions", EX / "november-v2" / "decisions.json")
    assert p.returncode == 0 and "Status: Ready for finance review" in p.stdout


def test_partial_decisions_stay_blocked(tmp_path):
    d = json.loads((EX / "november-v2" / "decisions.json").read_text())[:3]
    f = tmp_path / "partial.json"
    f.write_text(json.dumps(d))
    p = run(EX / "november-v1", "--decisions", f)
    assert p.returncode == 3 and "Status: Blocked" in p.stdout


def test_v2_recheck_required():
    p = run(EX / "november-v2")
    assert p.returncode == 3 and "Source updated after review. Recheck required." in p.stdout


def test_json_and_bundle_out(tmp_path):
    out = tmp_path / "bundle.json"
    p = run(EX / "november-v1", "--json", "--bundle-out", out)
    data = json.loads(p.stdout)
    assert data["result"]["status"] == "blocked" and json.loads(out.read_text())["rows"]


def test_missing_argument_is_a_usage_error():
    p = run()
    assert p.returncode == 2 and "usage" in p.stderr


def test_missing_folder_and_bad_decisions(tmp_path):
    assert run(tmp_path / "nope").returncode == 1
    bad = tmp_path / "bad.json"
    bad.write_text('{"action": "use_row_level"}')
    p = run(EX / "november-v1", "--decisions", bad)
    assert p.returncode == 1 and "expected a JSON list" in p.stderr
    p = run(EX / "november-v1", "--decisions", tmp_path / "absent.json")
    assert p.returncode == 1 and "missing file" in p.stderr


def test_unknown_decision_is_reported(tmp_path):
    f = tmp_path / "d.json"
    f.write_text(json.dumps([{"action": "approve_invoice"}]))
    p = run(EX / "november-v1", "--decisions", f)
    assert p.returncode == 3 and "matched nothing" in p.stdout
