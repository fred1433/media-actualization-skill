import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "media-actualization" / "scripts"))
import check_actualization as ca  # noqa: E402

EX = ROOT / "media-actualization" / "examples"


@pytest.fixture(scope="session")
def _v1():
    return ca.load_bundle(EX / "november-v1")


@pytest.fixture(scope="session")
def _v2():
    return ca.load_bundle(EX / "november-v2")


@pytest.fixture
def v1(_v1):
    return copy.deepcopy(_v1)


@pytest.fixture
def v2(_v2):
    return copy.deepcopy(_v2)


@pytest.fixture(scope="session")
def all_decisions():
    return json.loads((EX / "november-v2" / "decisions.json").read_text())
