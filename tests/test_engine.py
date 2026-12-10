import pytest

from tests.scenarios import SCENARIOS


@pytest.mark.parametrize("code,name,fn", SCENARIOS, ids=[s[0] for s in SCENARIOS])
def test_synthetic_scenario(code, name, fn):
    ok, detail = fn()
    assert ok, f"[{code}] {name} failed: {detail}"
