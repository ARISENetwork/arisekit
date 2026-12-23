"""Case perturbations: the study's retry and renumbering, the dataset record format, and refusal of changed inputs."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pipeline import backends
from pipeline.e2e import perturb
from pipeline.e2e.project import Project
from conftest import seed_case

ROUTE = dict(perturb.STUDY_ROUTE)


@pytest.fixture
def proj(tmp_path: Path) -> Project:
    Project.create(tmp_path / "p")
    seed_case(tmp_path / "p", with_table=False)
    return Project(tmp_path / "p")


def _candidates(n: int) -> str:
    return json.dumps({"wrapper": [{"id": 7, "category": "Age", "description": f"change {i}"} for i in range(n)]})


def _fake_calls(monkeypatch: pytest.MonkeyPatch, replies: list[Any]) -> list[dict[str, Any]]:
    """backends.call answering with `replies` in order; an exception in the list is raised. Returns the calls made."""
    calls: list[dict[str, Any]] = []

    def call(backend: str, model: str, system: str, prompt: str, **kw: Any) -> backends.CallResult:
        calls.append({"system": system, "prompt": prompt, **kw})
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return backends.CallResult(reply, {"backend": backend, "model": model})

    monkeypatch.setattr(backends, "call", call)
    return calls


def test_candidates_retry_once_on_count_then_keep_and_renumber(monkeypatch: pytest.MonkeyPatch, proj: Project) -> None:
    calls = _fake_calls(monkeypatch, [_candidates(19), _candidates(18)])
    [record] = perturb.generate_candidates(proj, None, ROUTE)
    assert len(calls) == 2 and calls[0]["system"] == "" and calls[0]["max_retries"] == 0
    case = proj.case("Syn002")
    assert case["presentation"] in calls[0]["prompt"] and case["recommendations"] in calls[0]["prompt"]
    assert "{case_text}" not in calls[0]["prompt"]
    assert record["status"] == "pass" and record["count"] == 18
    assert [c["id"] for c in record["candidates"]] == list(range(1, 19))
    rows = perturb.candidates_csv(proj).read_text(encoding="utf-8-sig").splitlines()
    assert rows[0] == "CaseId,PerturbationId,Category,Description" and rows[1] == "Syn002,1,Age,change 0"
    assert perturb.candidates_plan(proj, None, ROUTE) == []
    with pytest.raises(ValueError, match="another case text, prompt, or route"):
        perturb.candidates_plan(proj, None, {**ROUTE, "model": "anthropic/other"})


def test_candidates_plan_lists_a_repeated_case_once(proj: Project) -> None:
    assert perturb.candidates_plan(proj, ["Syn002", "Syn002"], ROUTE) == ["Syn002"]


def test_candidates_failing_twice_are_kept_apart(monkeypatch: pytest.MonkeyPatch, proj: Project) -> None:
    _fake_calls(monkeypatch, [backends.BackendError("down"), "not json"])
    [record] = perturb.generate_candidates(proj, None, ROUTE)
    assert record["status"] == "failed" and len(record["attempts"]) == 2
    assert not perturb.candidates_path(proj, "Syn002").exists()
    assert len(list((perturb.folder(proj) / "candidates" / "failed").glob("Syn002.*.json"))) == 1
    assert perturb.candidates_plan(proj, None, ROUTE) == ["Syn002"]


def test_failures_in_the_same_second_are_both_kept(monkeypatch: pytest.MonkeyPatch, proj: Project) -> None:
    monkeypatch.setattr(perturb, "now_iso", lambda _: "2000-01-01T00:00:00+00:00")
    path = perturb.candidates_path(proj, "Syn002")
    kept = [perturb._keep_failure(proj, path, {"attempt": n}) for n in (1, 2)]
    assert [json.loads(p.read_text())["attempt"] for p in kept] == [1, 2]


def test_apply_writes_study_records(monkeypatch: pytest.MonkeyPatch, proj: Project) -> None:
    selections = perturb.selections_csv(proj)
    selections.parent.mkdir(parents=True)
    selections.write_text("CaseId,PerturbationId,Category,Description\n"
                          "Syn002,12,Timeline,Duration 3 days → 5 days\nSyn002,4,Age,Age 40 → 45\n")
    calls = _fake_calls(monkeypatch, [backends.BackendError("down"), "  older text \n", "later text"])
    receipts = perturb.apply_selections(proj, selections, ROUTE, workers=1)
    assert len(calls) == 3 and all(c["system"] == "" for c in calls)
    assert [r["status"] for r in receipts].count("pass") == 3
    variants = perturb.folder(proj) / "variants"
    baseline = json.loads((variants / "Syn002.json").read_text())
    assert baseline == {"id": "Syn002", "base_id": "Syn002", "perturb_id": None, "n_perturbs": 2,
                        "candidate_id": None, "category": "baseline", "description": None,
                        "presentation": proj.case("Syn002")["presentation"]}
    first = (variants / "Syn002-0.json").read_text()
    assert not first.endswith("\n") and "\\u2192" in first  # the study's json.dumps(indent=2) bytes
    assert list(json.loads(first)) == list(perturb.RECORD_KEYS)
    assert json.loads(first)["candidate_id"] == 4 and json.loads(first)["presentation"] in {"older text", "later text"}
    assert json.loads((variants / "Syn002-1.json").read_text())["candidate_id"] == 12
    assert perturb.apply_plan(proj, perturb.read_selections(proj, selections), ROUTE) == []
    selections.write_text("CaseId,PerturbationId,Category,Description\nSyn002,4,Age,Age 40 → 46\n")
    with pytest.raises(ValueError, match="Syn002"):
        perturb.apply_plan(proj, perturb.read_selections(proj, selections), ROUTE)


def test_selections_saved_by_excel_are_read(proj: Project, tmp_path: Path) -> None:
    path = tmp_path / "s.csv"
    path.write_text("CaseId,PerturbationId,Category,Description\r\nSyn002,1,Age,Age 40 → 45\r\n",
                    encoding="utf-8-sig", newline="")
    assert perturb.read_selections(proj, path)["Syn002"][0]["description"] == "Age 40 → 45"


def test_selections_refuse_unknown_cases_and_repeats(proj: Project, tmp_path: Path) -> None:
    path = tmp_path / "s.csv"
    path.write_text("CaseId,PerturbationId,Category,Description\nNope,1,Age,x\n")
    with pytest.raises(ValueError, match="not in the project"):
        perturb.read_selections(proj, path)
    path.write_text("CaseId,PerturbationId,Category,Description\nSyn002,1,Age,x\nSyn002,1,Age,x\n")
    with pytest.raises(ValueError, match="more than once"):
        perturb.read_selections(proj, path)
