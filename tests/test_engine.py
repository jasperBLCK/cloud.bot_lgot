from tests.scenarios import SCENARIOS


def test_all_synthetic_scenarios():
    for code, name, fn in SCENARIOS:
        ok, detail = fn()
        assert ok, f"[{code}] {name} failed: {detail}"
