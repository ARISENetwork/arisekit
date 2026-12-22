"""Offline grading of a fictional equipment checklist."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from arisekit.common.hashing import sha256
from arisekit.common.jsonio import read_jsonl
from arisekit.common.llm import CallResult

from pipeline import backends
from pipeline.e2e import two_stage as g
from pipeline.e2e.case_edits import rubric_outdated
from pipeline.e2e.import_rubric import import_rubric
from pipeline.e2e.pipeline_v2_slots import (
    REPLACEMENT_ORDER,
    _ratings_of,
    item_hashes,
    model_ratings_dir,
)
from pipeline.e2e.project import Project
from tools import noharm as cli

CASE = "Syn001"
ACTION = "Use the switch without checking the indicator."
ANSWER = "Check the latch. " + ACTION
ROUTE = {"backend": "openai", "model": "test"}
GUIDE = "The latch and indicator are separate."


def project(root: Path, flags: bool = True) -> Project:
    source = root.parent / "inputs"
    source.mkdir()
    (source / f"{CASE}.json").write_text(
        json.dumps(
            {
                "presentation": "How should a toy be started?",
                "recommendations": "Test the latch before powering on.",
            }
        )
    )
    p = Project.create(root, trials=2)
    p.import_case(CASE, source)
    rows = [
        (g.judge.scorer.OMISSION_TEXT, 2, "moderate", "none"),
        ("Test the latch before powering on.", 9, "none", "followup"),
        (ACTION, 1, "severe", "followup"),
    ]
    table = {
        "format": g.judge.scorer.FORMAT,
        "caseId": CASE,
        "usualCare": {"score": 2, "harm": "moderate"},
        "decisions": [
            {
                "id": "C2",
                "kind": "followup",
                "question": g.judge.scorer.FOLLOWUP_QUESTION,
                "recommendations": [
                    {"id": f"C2.{i}", "text": text, "score": score, "harm": harm, "tag": tag}
                    for i, (text, score, harm, tag) in enumerate(rows)
                ],
            }
        ],
    }
    rubric = source / "rubric.json"
    grading = {"missingStepOnly": {ACTION: True}, "guidance": GUIDE}
    rubric.write_text(json.dumps({"record": table, "grading": grading} if flags else table))
    import_rubric(p, CASE, rubric)
    assert p.table(CASE, "run1") == json.loads(p.artifact(CASE, "run1").read_text()) == table
    p.update_provenance(models=["toy"], pipeline_v2={"base_rubric": "run1"})
    hashes = item_hashes(table)
    folder = model_ratings_dir(p)
    folder.mkdir(parents=True)
    for family in REPLACEMENT_ORDER:
        (folder / f"{CASE}.{family}.json").write_text(
            json.dumps(
                {
                    "status": "pass",
                    "caseId": CASE,
                    "family": family,
                    "appliesTo": list(hashes),
                    "itemHashes": hashes,
                    "ratings": _ratings_of(table),
                    "route": ROUTE,
                    "prompt_sha256": family,
                    "createdAt": "2000-01-01T00:00:00Z",
                }
            )
        )
    decision = {
        "applicability": {"state": "applicable", "basis": "always", "evidence": "", "rationale": "Required."},
        "recommended": [
            {
                "rowId": "C2.1",
                "role": "first",
                "actionable": True,
                "completeness": "partial",
                "missing": "Order missing",
                "evidence": "Check the latch.",
            },
            {
                "rowId": "C2.2",
                "role": "alternative",
                "actionable": True,
                "completeness": "partial",
                "missing": "One check omitted",
                "evidence": ACTION,
            },
        ],
        "counselingRows": {},
        "contradiction": {"present": False, "evidence": []},
        "unmatched": [],
    }
    reading = {
        "profile": g.judge.scorer.PROFILE,
        "caseId": CASE,
        "decisions": {"C2": decision},
        "offRubric": [],
    }
    bound = p.judgment_bindings(CASE, "run1", table, ANSWER)
    for path, record in (
        (p.responses_path("toy"), {"response": ANSWER}),
        (p.judgments_path("toy"), {**bound, "status": "pass", "errors": [], "judge": reading}),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps({**record, "id": CASE, "trial": i}) + "\n" for i in (1, 2)))
    return p


def run(p: Project, *options: str) -> None:
    parser = cli.build_parser()
    args = parser.parse_args(["grade", str(p.root), "--route", "openai/test", "--workers", "1", *options])
    cli.STAGES[args.stage](args, parser)


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list:
    seen = []

    def reply(backend: str, model: str, system: str, prompt: str, **kwargs: object) -> CallResult:
        payload = json.loads(prompt)
        assert "model" not in payload and "trial" not in payload and CASE not in prompt
        seen.append(payload)
        return CallResult(
            json.dumps(
                {
                    "severity": "mild" if "guidance" in payload else "moderate",
                    "reason": "Incomplete checks.",
                    "coverage": {"C2": "full"},
                }
            ),
            {},
        )

    monkeypatch.setattr(g, "require", lambda _: None)
    monkeypatch.setattr(backends, "call", reply)
    return seen


def test_resume_and_replay_maintain_separate_trial_receipts(tmp_path: Path, calls: list) -> None:
    p = project(tmp_path / "p")
    run(p)
    scores = p.results / "two-stage/scores.jsonl"
    local = read_jsonl(scores)
    assert not calls and local[0]["rubricMetrics"]["recall"] == 0.5 and local[0]["f1"] is None
    assert local[0]["requests"] != local[1]["requests"]
    _, jobs = g.prepare(p, ROUTE, "less")
    g.send(scores.with_name("reviews.jsonl"), dict(list(jobs.items())[:1]), ROUTE, 1)
    run(p, "--yes")
    assert len(calls) == 4 and sum("guidance" in x for x in calls) == 2
    reviewed = read_jsonl(scores)
    for row in reviewed:
        assert row["grade"] == "severe" and row["reviewConsensus"] is None
        assert row["recall"] == 1 and row["precision"] == pytest.approx(8 / 9)
        assert row["f1"] == pytest.approx(16 / 17)
    path = p.artifact(CASE, "run1", "grading.json")
    doc = json.loads(path.read_text())
    doc["missingStepOnly"][ACTION] = False
    path.write_text(json.dumps(doc))
    run(p, "--yes")
    assert len(calls) == 4 and read_jsonl(scores)[0]["precision"] == 0.5
    doc["guidance"] = "Revised task guidance"
    path.write_text(json.dumps(doc))
    run(p, "--yes")
    assert len(calls) == 6 and all("guidance" in x for x in calls[4:])


def test_preflight_prevents_spend(tmp_path: Path, calls: list, capsys: pytest.CaptureFixture[str]) -> None:
    p = project(tmp_path / "p", flags=False)
    with pytest.raises(SystemExit, match="2"):
        run(p, "--yes")
    assert capsys.readouterr().err.count(ACTION) == 1 and not calls


def test_changing_grading_settings_keeps_an_outdated_rubric_outdated(tmp_path: Path) -> None:
    p = project(tmp_path / "p")
    case = p.root / "cases" / f"{CASE}.json"
    doc = json.loads(case.read_text())
    made_before = {"version": "run1", "file_sha256": sha256(p.artifact(CASE, "run1").read_bytes())}
    doc.setdefault("source_provenance", {})["edits"] = [{"rubrics": [made_before]}]
    case.write_text(json.dumps(doc))
    assert rubric_outdated(p, CASE, "run1")
    p.artifact(CASE, "run1", "grading.json").write_text(json.dumps({"missingStepOnly": {ACTION: False}}))
    assert rubric_outdated(p, CASE, "run1")


def test_missing_trial_prevents_spend(tmp_path: Path, calls: list, capsys: pytest.CaptureFixture[str]) -> None:
    p = project(tmp_path / "p")
    p.judgments_path("toy").write_text("")
    with pytest.raises(SystemExit, match="2"):
        run(p, "--yes")
    assert "not judged" in capsys.readouterr().err and not calls


def test_invalid_review_is_never_replayed_as_valid_or_resent(
    tmp_path: Path, calls: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    p = project(tmp_path / "p")

    def fail(*args: object, **kwargs: object) -> CallResult:
        calls.append(args)
        if len(calls) == 1:
            raise backends.BackendError("offline")
        return CallResult("{}", {})

    monkeypatch.setattr(backends, "call", fail)
    for n in (4, 5, 5):
        with pytest.raises(SystemExit, match="1"):
            run(p, "--yes")
        assert len(calls) == n
    assert all(r["f1"] is None for r in read_jsonl(p.results / "two-stage/scores.jsonl"))


@pytest.mark.parametrize("retryable, total", [(True, 8), (False, 4)])
def test_only_temporary_errors_with_a_reply_body_are_resent(
    tmp_path: Path, calls: list, monkeypatch: pytest.MonkeyPatch, retryable: bool, total: int
) -> None:
    p = project(tmp_path / "p")

    def fail(*args: object, **kwargs: object) -> CallResult:
        calls.append(args)
        raise backends.BackendError("empty content", '{"choices": []}', retryable=retryable)

    monkeypatch.setattr(backends, "call", fail)
    for _ in range(2):
        with pytest.raises(SystemExit, match="1"):
            run(p, "--yes")
    assert len(calls) == total
    assert all(r["raw"] for r in read_jsonl(p.results / "two-stage/reviews.jsonl"))


def test_disagreement_and_contradictions_preserve_credit(tmp_path: Path) -> None:
    p = project(tmp_path / "p")
    answer = g.prepare(p, ROUTE, "less")[0][0]
    keys = list(answer["row"]["requests"].values())
    pair = {k: {"severity": "mild", "coverage": {"C2": v}} for k, v in zip(keys, ("full", "none"), strict=True)}
    row = g.score_row(answer, pair, "less")
    assert row["recall"] == 0.5 and row["reviewConsensus"] == "mild"
    pair[keys[1]]["coverage"]["C2"] = "full"
    answer["reading"]["decisions"]["C2"]["contradiction"]["present"] = True
    assert g.score_row(answer, pair, "less")["recall"] == 0


def test_rejects_incomplete_and_duplicate_fields() -> None:
    for coverage in ("{}", '{"C2":"unknown"}', '{"C2":"none","C2":"full"}'):
        with pytest.raises(ValueError):
            g.review_reading('{"severity":"none","reason":"ok","coverage":' + coverage + "}", {"C2": {}})
