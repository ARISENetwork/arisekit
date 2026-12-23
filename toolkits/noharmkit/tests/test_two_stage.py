"""Offline grading of a fictional equipment checklist."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from arisekit.common.hashing import sha256
from arisekit.common.jsonio import read_jsonl
from arisekit.common.llm import CallResult

from pipeline import backends
from pipeline.e2e import pipeline_v2_upgrade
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
from pipeline.e2e.score import score
from tools import noharm as cli

CASE = "Syn001"
ACTION = "Use the switch without checking the indicator."
ANSWER = "Check the latch. " + ACTION
ROUTE = {"backend": "openai", "model": "test"}
GUIDE = "The latch and indicator are separate."
COVERED = {"N1": "full", "N2": "full", "N3": "full"}
REPLY = {"severity": "mild", "severe_share": 10, "reason": "Incomplete checks.", "coverage": COVERED}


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
        assert "toy" not in prompt.replace("How should a toy", "") and CASE not in prompt
        seen.append(prompt)
        return CallResult(json.dumps(REPLY), {})

    monkeypatch.setattr(g, "require", lambda _: None)
    monkeypatch.setattr(backends, "call", reply)
    return seen


def scores(p: Project) -> list[dict]:
    return read_jsonl(p.scored_path("toy"))


def stage_one(p: Project) -> g.Answer:
    judgment = p.passed_judgments("toy")[0][(CASE, 1)]
    return g.assess(p, "toy", (CASE, 1), judgment, ANSWER)


def test_scores_stay_provisional_until_both_reviews_and_replay_free(tmp_path: Path, calls: list) -> None:
    p = project(tmp_path / "p")
    run(p)
    local = scores(p)[0]
    assert not calls and not local["final"] and local["reviewStatus"] == "pending"
    assert local["worstError"] == "severe" and local["recall"] == 0.5 and local["f1"] == local["rubricMetrics"]["f1"]
    jobs = g.prepare(p, ROUTE)
    assert len(jobs) == 4
    g.send(g.reviews_path(p), dict(list(jobs.items())[:1]), ROUTE, 1)
    run(p, "--yes")
    assert len(calls) == 4 and sum(GUIDE in x for x in calls) == 2
    for row in scores(p):
        assert row["final"] and row["worstError"] == "mild" and row["rubricGrade"] == "severe"
        assert row["recall"] == 1 and row["precision"] == pytest.approx(8 / 9)
        assert row["f1"] == pytest.approx(16 / 17)
    path = g.grading_path(p, CASE, "run1")
    doc = json.loads(path.read_text())
    doc["missingStepOnly"][ACTION] = False
    path.write_text(json.dumps(doc))
    assert score(p.root)[1] == [] and len(calls) == 4
    assert scores(p)[0]["precision"] == 0.5 and scores(p)[0]["final"]
    doc["guidance"] = "Revised task guidance"
    path.write_text(json.dumps(doc))
    run(p, "--yes")
    assert len(calls) == 6 and all("Revised task guidance" in x for x in calls[4:])


def test_missing_key_leaves_the_review_route_alone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    p = project(tmp_path / "p")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(RuntimeError):
        g.review(p, ROUTE, approve=True)
    assert g.review_route(p) != ROUTE


def test_unlabeled_harmful_item_leaves_only_f1_blank(tmp_path: Path, calls: list) -> None:
    p = project(tmp_path / "p", flags=False)
    settings = g.grading_path(p, CASE, "run1")
    settings.write_text(json.dumps({"guidance": GUIDE}))
    with pytest.raises(SystemExit, match="1"):
        run(p, "--yes")
    row = scores(p)[0]
    assert len(calls) == 4 and ACTION in p.report_path.read_text()
    assert row["worstError"] == "mild" and row["f1"] is None and not row["final"]
    assert json.loads(settings.read_text()) == {"guidance": GUIDE, "missingStepOnly": {ACTION: None}}
    settings.write_text(settings.read_text().replace("null", "true"))
    run(p, "--yes")
    assert len(calls) == 4 and all(r["final"] and r["f1"] is not None for r in scores(p))
    assert json.loads(settings.read_text())["missingStepOnly"] == {ACTION: True}


@pytest.mark.parametrize(
    "rubric, shares, first, expected",
    [
        ("severe", (70, 70), "mild", "severe"),
        ("severe", (69, 70), "severe", "moderate"),
        ("moderate", (75, 75), "none", "severe"),
        ("moderate", (74, 75), "severe", "moderate"),
        ("none", (0, 40), "mild", "mild"),
    ],
)
def test_final_severity_cutoffs(rubric: str, shares: tuple[int, int], first: str, expected: str) -> None:
    pair = [{"severity": first, "severe_share": shares[0]}, {"severity": "none", "severe_share": shares[1]}]
    assert g.final_grade(rubric, pair) == expected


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


def fail_judgment(p: Project, trial: int) -> None:
    path = p.judgments_path("toy")
    rows = [{**r, "status": "failed", "errors": ["bad reply"]} if r["trial"] == trial else r for r in read_jsonl(path)]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def test_failed_judgment_is_left_out_only_with_allow_partial(
    tmp_path: Path, calls: list, capsys: pytest.CaptureFixture[str]
) -> None:
    p = project(tmp_path / "p")
    fail_judgment(p, 2)
    with pytest.raises(SystemExit, match="2"):
        run(p, "--yes")
    assert "--allow-partial" in capsys.readouterr().err and not calls
    run(p, "--yes", "--allow-partial")
    assert len(calls) == 2 and [(r["trial"], r["final"]) for r in scores(p)] == [(1, True)]
    assert "failed or unresolved judgment" in p.report_path.read_text()


def test_upgrade_reviews_and_scores_past_a_failed_judgment(
    tmp_path: Path, calls: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    p = project(tmp_path / "p")
    fail_judgment(p, 2)
    monkeypatch.setattr(pipeline_v2_upgrade.judge, "judge", lambda *args, **kwargs: [])
    routes = dict.fromkeys([*REPLACEMENT_ORDER, "judge", "review"], ROUTE)
    summary = pipeline_v2_upgrade.upgrade(p.root, "run1", routes, True)
    assert len(calls) == 2 and summary["judgments"] == 1 and summary["notFinal"] == 0
    assert [(f["trial"], f["errors"]) for f in summary["judgingFailures"]] == [(2, ["bad reply"])]
    assert [(r["trial"], r["final"]) for r in scores(p)] == [(1, True)] and summary["report"]


def test_invalid_review_is_resent_only_on_request(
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
    assert not any(r["final"] for r in scores(p)) and "Review errors" in p.report_path.read_text()
    monkeypatch.setattr(backends, "call", lambda *args, **kwargs: CallResult(json.dumps(REPLY), {}))
    run(p, "--yes", "--retry-invalid")
    assert all(r["final"] for r in scores(p))
    with g.reviews_path(p).open("a") as receipts:
        receipts.writelines(
            json.dumps({**r, "status": "invalid", "error": "late"}) + "\n" for r in read_jsonl(g.reviews_path(p))
        )
    score(p.root)
    assert all(r["final"] for r in scores(p))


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
    answer = stage_one(project(tmp_path / "p"))
    pair = [{"coverage": COVERED}, {"coverage": dict.fromkeys(COVERED, "none")}]
    assert g.metrics(answer, pair)["recall"] == 0.5
    pair[1]["coverage"] = COVERED
    assert g.metrics(answer, pair)["recall"] == 1
    answer.reading["decisions"]["C2"]["contradiction"]["present"] = True
    assert g.metrics(answer, pair)["recall"] == 0


def test_placeholders_inside_an_answer_are_not_filled(tmp_path: Path) -> None:
    prompt = g.review_prompt("case", "Say {{findings}} and {{guidance}}.", GUIDE, "none", [], False)
    assert "Say {{findings}} and {{guidance}}." in prompt and prompt.count(GUIDE) == 1


def test_rejects_incomplete_and_duplicate_fields() -> None:
    for coverage in ("{}", '{"N1":"unknown"}', '{"N1":"none","N1":"full"}'):
        with pytest.raises(ValueError):
            g.review_reading('{"severity":"none","severe_share":0,"coverage":' + coverage + "}", {"N1": {}})
    for reply in ('{"severity":"none","coverage":{}}', '{"severity":"uncertain","severe_share":0}'):
        with pytest.raises(ValueError):
            g.review_reading(reply, {})
