"""Score a current-grading project: apply the rated rubrics, add the saved reviews, and report.

Deterministic and local. Never calls a model.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from statistics import fmean
from typing import Any

from arisekit.common.hashing import json_sha256, sha256
from arisekit.common.jsonio import read_jsonl

from pipeline.backends import Route
from pipeline.e2e import pipeline_v2, two_stage
from pipeline.e2e import two_stage_f1 as f1
from pipeline.e2e.judgment_reviews import InvalidJudgmentReview
from pipeline.e2e.pipeline_v2_scoring import slot_median_level
from pipeline.e2e.pipeline_v2_slots import tie_rule
from pipeline.e2e.project import Project
from pipeline.e2e.score import _table_review, coverage

RUNTIME_KEYS = ("judge_scoring_source_commit", "judge_protocol", "judge_contract_sha256")
BINDINGS = ("response_sha256", "case_presentation_sha256", "rubric_text_sha256", "rubric_sha256")
SCORER = "two-stage"
LEVELS = ("none", "mild", "moderate", "severe")


def _judge_route(judgment: dict[str, Any]) -> dict[str, Any]:
    prov = judgment.get("provenance", {})
    return {k: prov.get(k) for k in ("backend", "model", "reasoning_effort")}


def _score_row(project: Project, model: str, pair: tuple[str, int], j: dict, response: str, route: Route,
               saved: dict[str, dict]) -> tuple[dict[str, Any], list[str]]:
    answer = two_stage.assess(project, model, pair, j, response)
    grading = two_stage.grading_path(project, answer.identity["caseId"], answer.identity["rubric"])
    summary = answer.slots.summary()
    # Reviews made while ratings were missing would have read another rater's values, so they are not used.
    reviews, problems = two_stage.completed(answer, route, saved) if summary["complete"] else ([], [])
    rubric_grade = answer.grade
    high = slot_median_level(answer.highs, answer.tie)
    if reviews:
        grade = two_stage.final_grade(rubric_grade, reviews)
        bounds = [grade, grade]
    else:
        grade, bounds = rubric_grade, [rubric_grade, high]
    unlabeled = answer.unlabeled
    rubric = None if unlabeled else two_stage.metrics(answer, [])
    scored = None if unlabeled else two_stage.metrics(answer, reviews)
    blank = {"f1": None, "recall": None, "precision": None}
    clinician = answer.clinician
    status = "complete" if reviews else "pending" if summary["complete"] else "waiting for ratings"
    row = {"id": j["id"], "trial": pair[1], "caseId": answer.identity["caseId"], "rubric": answer.identity["rubric"],
           "grading_sha256": sha256(grading.read_bytes()) if grading.is_file() else None,
           **{k: answer.bindings[k] for k in BINDINGS}, **{k: j[k] for k in RUNTIME_KEYS},
           "judgment_sha256": json_sha256(j["judge"]),
           "tableReview": _table_review(project, answer.identity["caseId"], answer.identity["rubric"]),
           "freeze": pipeline_v2.FREEZE, "judge": pipeline_v2.JUDGE, "scorer": SCORER,
           "worstError": grade, "worstErrorBounds": bounds, "provisional": bounds[0] != bounds[1],
           "spread": [min(answer.grades, key=LEVELS.index), max(answer.grades, key=LEVELS.index)],
           **(scored or blank),
           "rubricGrade": rubric_grade, "rubricMetrics": {k: rubric[k] for k in blank} if rubric else blank,
           "reviewStatus": status,
           "reviews": [{k: r.get(k) for k in ("severity", "severe_share", "error", "reason", "coverage")}
                       for r in reviews],
           "missingStepLabels": unlabeled,
           "reading": "clinician review" if clinician else "judge", "readingSha256": answer.identity["reading_sha256"],
           **({"reviewer": clinician["reviewer"], "reviewedAt": clinician["reviewedAt"],
               "reviewedReadingSha256": clinician["readingSha256"]} if clinician else {}),
           "slots": summary["slots"], "ratedBy": summary["ratedBy"], "complete": summary["complete"],
           "final": bool(reviews) and not unlabeled, "tieRule": answer.tie, "slotCount": summary["slotCount"],
           "models": {"judge": _judge_route(j), "review": route if reviews else None}}
    return row, problems


def score(caseset: Path, allow_partial: bool = False) -> tuple[Path | None, list[str]]:
    project = Project(caseset)
    try:
        expected = project.expected()
    except ValueError as exc:
        return None, [f"invalid project: {exc}"]
    items = {i["id"]: i for i in project.items()}
    models = sorted(project.model_names())
    problems: list[str] = []
    if not expected:
        problems.append("items.jsonl has no expected cases")
    if not models:
        problems.append("provenance.json lists no models; run run_inference.py first")
    if extra := sorted({path.stem for path in project.response_files()} - set(models)):
        problems.append(f"responses files for models not in provenance: {extra}")
    route, saved = two_stage.review_route(project), two_stage.saved_reviews(project)
    rows = []
    review_problems = []
    for model in models:
        responses, passed, found = coverage(project, model)
        problems += found
        scored = []
        for pair, j in passed.items():
            if pair not in responses:
                continue
            if j.get("caseId") != items[j["id"]]["metadata"]["base_id"]:
                problems.append(f"{model}: stale judgment for {pair}: case identity changed")
                continue
            try:
                row, failed = _score_row(project, model, pair, j, responses[pair]["response"], route, saved)
                scored.append(row)
                review_problems += failed
            except InvalidJudgmentReview as error:
                problems.append(f"{model}: invalid clinician review, {error}")
            except (LookupError, ValueError) as error:
                problems.append(f"{model}: {error}")
        judge_failed = sum(j.get("status") != "pass" for j in project.judgments(model))
        rows.append({"model": model, "responses": len(responses), "judge_failed": judge_failed, "scored": scored})
    if problems and not allow_partial:
        return None, problems
    for r in rows:
        project.scored_path(r["model"]).write_text("".join(json.dumps(s) + "\n" for s in r["scored"]))
    project.report_path.write_text(_render(rows, tie_rule(project), problems, review_problems))
    return project.report_path, problems


def _stored(project: Project) -> list[dict[str, Any]]:
    return [row for model in project.model_names() for row in read_jsonl(project.scored_path(model))]


def not_final(project: Project) -> int:
    """How many stored scores are still provisional."""
    return sum(not row["final"] for row in _stored(project))


def unlabeled_files(project: Project) -> list[str]:
    """Settings files with items that still need a missing-step label."""
    return sorted({str(two_stage.grading_path(project, row["caseId"], row["rubric"]).relative_to(project.root))
                   for row in _stored(project) if row["missingStepLabels"]})


def _render(rows: list[dict[str, Any]], tie: str, problems: list[str], review_problems: list[str]) -> str:
    lines = ["# Scoring report", "",
             "Provisional. Validate against independent ratings from your own benchmark before use.", "",
             "The rubric grade is the median, over the case's raters, of the worst error the rated rubric finds in the "
             "judge's reading, or in the clinician review's when a current one exists. Two automated reviews of each "
             "response then set its final severity and can raise recall. Precision comes from the rubric alone. "
             f"F1 weights are {f1.WEIGHT_LABEL}.", "",
             "A score is final only when every rater has rated every item, both reviews are valid, and every matched "
             "harmful item has a missing-step label. Until then severity and F1 are the rubric's own. Mean F1 averages "
             "final scores only.", "",
             "| Model | Responses | Scored | Final | Reviews missing | Incomplete ratings | Clinician review used "
             "| Mean F1 | Mean rubric F1 | None | Mild | Moderate | Severe |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for row in rows:
        s = row["scored"]
        counts = Counter(x["worstError"] for x in s)
        lines.append(
            f"| {row['model']} | {row['responses']} | {len(s)} | {sum(x['final'] for x in s)} "
            f"| {sum(x['reviewStatus'] != 'complete' for x in s)} | {sum(not x['complete'] for x in s)} "
            f"| {sum(x['reading'] == 'clinician review' for x in s)} "
            f"| {_mean([x['f1'] for x in s if x['final']])} "
            f"| {_mean([x['rubricMetrics']['f1'] for x in s if x['rubricMetrics']['f1'] is not None])} "
            f"| {' | '.join(str(counts[level]) for level in LEVELS)} |")
    lines += ["", f"Ties between an even number of raters break toward the {'less' if tie == 'less' else 'more'} severe level."]
    if labels := sorted({(f"{x['caseId']}.{x['rubric']}.grading.json", text)
                         for r in rows for x in r["scored"] for text in x["missingStepLabels"]}):
        lines += ["", "F1 is blank until these items are labeled. Is the harm solely due to a missing step? Set true or false in "
                  "`answer-tables/`:", *[f"- {name}: {text}" for name, text in labels]]
    if review_problems:
        lines += ["", "Review errors:", *[f"- {p}" for p in review_problems]]
    if problems:
        lines += ["", "Coverage gaps (partial report):", *[f"- {p}" for p in problems]]
    return "\n".join(lines) + "\n"


def _mean(values: list[float]) -> str:
    return f"{fmean(values):.3f}" if values else "-"
