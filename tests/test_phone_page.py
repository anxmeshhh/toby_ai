"""The page on your phone (phone/): its lock, and what it shows, against a pretend PC. Nothing here leaves this PC."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).parent
PAGE = HERE.parent / "phone"
EXAMPLE = json.loads((HERE / "phone_example.json").read_text("utf-8"))


@pytest.fixture(scope="module")
def node():
    """What tests/phone_lock.mjs says. Module-wide, so it runs before conftest.py takes real programs away."""
    if not shutil.which("node"):
        pytest.skip("needs Node")
    return subprocess.run(["node", str(HERE / "phone_lock.mjs")], capture_output=True, text=True, timeout=60)


def test_the_lock_makes_and_opens_the_same_bytes_as_the_pc(node):
    assert node.returncode == 0, node.stderr
    digits = json.loads(node.stdout)["digits"]
    assert digits == EXAMPLE.get("check", "5921")
