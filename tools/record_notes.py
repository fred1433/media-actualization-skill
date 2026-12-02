"""Bind the notes Claude wrote during the build to the exact data they were written for.

Each note gets the fingerprint of the controller output it describes. If the data or
the state changes, the fingerprint no longer matches and the page hides the note.

    python tools/record_notes.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "media-actualization" / "scripts"))
import check_actualization as ca  # noqa: E402

EX = ROOT / "media-actualization" / "examples"


def main() -> None:
    text = json.loads((ROOT / "tools" / "claude_notes_text.json").read_text())
    for name in ("november-v1", "november-v2"):
        folder = EX / name
        notes_path = folder / "claude_notes.json"
        if notes_path.exists():
            notes_path.unlink()
        bundle = ca.load_bundle(folder)
        base = bundle["decisions"]
        if name == "november-v1":
            all_decisions = json.loads((EX / "november-v2" / "decisions.json").read_text())
            states = {"none": base, "all": all_decisions}
        else:
            r0 = ca.check(bundle)
            rechecks = [dict(a["params"], action=a["action"], by="Reviewer")
                        for e in r0["exceptions"] if e["kind"] == "source_changed" for a in e["actions"]]
            states = {"none": base, "recheck": base + rechecks}
        first = ca.check(bundle, states["none"])
        fps = {e["id"]: e["fingerprint"] for e in first["exceptions"]}
        out = {"written_by": text["written_by"], "exception_notes": [], "close_notes": []}
        for n in text[name]["exception_notes"]:
            out["exception_notes"].append(dict(n, fingerprint=fps[n["exception_id"]]))
        for c in text[name]["close_notes"]:
            res = ca.check(bundle, states[c["decisions"]])
            out["close_notes"].append({"state": c["state"], "fingerprint": res["fingerprint"], "text": c["text"]})
        notes_path.write_text(json.dumps(out, indent=2) + "\n")
        bundle = ca.load_bundle(folder)
        v = ca.validate_notes(bundle, ca.check(bundle))
        assert not v["rejected"], v["rejected"]
        print(name, "notes shown:", sorted(v["exception_notes"]), "close:", bool(v["close_note"]))


if __name__ == "__main__":
    main()
