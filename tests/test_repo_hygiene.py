"""The public repository holds the demo only: no prospect, marketplace or account data."""
import re
import subprocess

import check_actualization as ca

ROOT = ca.Path(__file__).resolve().parents[1]
SELF = ca.Path(__file__).resolve()
# Written split or escaped so this file stays clean too; it is also skipped below.
PATTERNS = [
    "imagin" + "arium", "up" + "work", "million" + "verifier", "sted" + "man", "welles" + "ley", "new" + "bury",
    r"670\s?k", r"\$" + "670", r"(?<![\d.])38[.,]92(?!\d)", r"(?<![\d.])4[.,]99(?!\d)", r"78 reviews",
    r"[A-Za-z0-9._%+-]+" + "@" + r"[A-Za-z0-9.-]+\.[A-Za-z]{2,}", chr(0x2014), "Claude-" + "Session",
]


def tracked_files():
    out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=ROOT,
                         capture_output=True, text=True, check=True).stdout.split()
    return [ROOT / f for f in out if (ROOT / f).is_file() and (ROOT / f).resolve() != SELF]


def test_nothing_private_in_the_repo():
    hits = []
    for f in tracked_files():
        text = f.read_text(errors="ignore")
        for p in PATTERNS:
            for m in re.finditer(p, text, flags=re.I):
                hits.append(f"{f.relative_to(ROOT)}: {m.group(0)!r}")
    assert hits == []


def test_this_file_has_no_literal_dash():
    assert chr(0x2014) not in SELF.read_text()
