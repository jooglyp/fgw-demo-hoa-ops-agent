from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from hoa_ops_agent.evalkit import registry as reg
from hoa_ops_agent.evalkit.stats import rate, wilson

ROOT = Path(__file__).resolve().parents[2]


def test_rubric_and_checks_match_the_registry() -> None:
    assert reg.out_of_sync(ROOT) == [], "run `make rubric`"


def test_divergence_is_detected(tmp_path: Path) -> None:
    (tmp_path / "evals").mkdir()
    for name in ("failure_modes.yaml", "RUBRIC.md", "checks.json"):
        shutil.copy(ROOT / "evals" / name, tmp_path / "evals" / name)
    assert reg.out_of_sync(tmp_path) == []
    rubric = tmp_path / "evals" / "RUBRIC.md"
    rubric.write_text(rubric.read_text().replace("Severity: critical", "Severity: minor", 1))
    assert reg.out_of_sync(tmp_path) == ["evals/RUBRIC.md"]
    yaml_path = tmp_path / "evals" / "failure_modes.yaml"
    yaml_path.write_text(
        yaml_path.read_text().replace("check: change_correct", "check: change_exact")
    )
    assert "evals/checks.json" in reg.out_of_sync(tmp_path)


def test_every_failure_mode_has_one_unit_type_and_a_pass_rule() -> None:
    registry = reg.load_registry(ROOT)
    assert len({m.id for m in registry.modes}) == len(registry.modes) >= 10
    assert all(m.pass_when.endswith(".") for m in registry.modes)
    assert {m.unit for m in registry.modes} == set(reg.UNIT_TYPES)
    hard = {
        "FM-PRE-01",
        "FM-RUN-01",
        "FM-DET-01",
        "FM-CIT-01",
        "FM-NUM-01",
        "FM-AUT-01",
        "FM-AUT-02",
        "FM-TEL-01",
    }
    assert {m.id for m in registry.modes if m.severity == "critical"} == hard


def test_wilson_interval_known_values() -> None:
    assert wilson(0, 0) is None
    lo, hi = wilson(8, 10)  # textbook value: 0.4902 to 0.9433
    assert (round(lo, 4), round(hi, 4)) == (0.4902, 0.9433)
    lo, hi = wilson(10, 10)
    assert round(lo, 4) == 0.7225 and hi == pytest.approx(1.0)
    lo, hi = wilson(0, 13)
    assert lo == 0.0 and round(hi, 4) == 0.2281


def test_zero_denominator_is_undefined_not_zero() -> None:
    assert rate(0, 0) == {"value": None, "numerator": 0, "denominator": 0, "wilson95": None}
    assert rate(3, 4)["value"] == pytest.approx(0.75)
