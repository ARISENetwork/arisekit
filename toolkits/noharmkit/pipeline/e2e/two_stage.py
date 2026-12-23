"""Grade answers in two stages: apply the rated rubrics to the judge's reading, then have two reviews check the result.

Stage 1 is local and free. Stage 2 makes two paid calls per answer, which set the final severity and can raise recall.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from statistics import fmean
from typing import Any

from arisekit.common.files import atomic_write, check_destination
from arisekit.common.hashing import json_sha256
from arisekit.common.jsonio import (
    append_jsonl,
    duplicate_keys,
    extract_json,
    json_text,
    read_jsonl,
    strict_json_object,
)
from arisekit.common.logs import log, now_iso

from pipeline import backends
from pipeline.backends import Route
from pipeline.e2e import pipeline_v2 as judge
from pipeline.e2e import two_stage_f1 as f1
from pipeline.e2e.judgment_reviews import current_judgment_review
from pipeline.e2e.pipeline_v2_rate import defaults
from pipeline.e2e.pipeline_v2_scoring import (
    MIN_SLOTS,
    TieRule,
    slot_median_level,
    slot_median_value,
)
from pipeline.e2e.pipeline_v2_slots import (
    SlotSet,
    require_current_grading,
    slot_set,
    tie_rule,
)
from pipeline.e2e.project import Pair, Project
from pipeline.e2e.score import coverage
from tools.cli import require

LEVELS = ("none", "mild", "moderate", "severe")
# The second review also reads the case guidance, when there is any.
REVIEWS = ("plain", "guided")
# Mean share of specialists, as the reviews estimate it, needed to keep a severe rubric grade or raise one to severe.
KEEP_SEVERE, RAISE_SEVERE = 70, 75
TEMPLATE = Path(__file__).with_name("two_stage_prompt.md")
OMISSION = "omission (the answer gives\nno acceptable approach for that need)"
OMISSION_REVIEWED = "omission (a need left wholly or partly unmet)"
GUIDANCE_RULE = (
    " Case guidance, written in advance from the consultation alone, describes the appropriate path and notes errors "
    "that would be at most moderate for this patient; it never makes an error severe."
)
COVERAGE = """For each review_id, check the answer against that particular need. The quoted evidence is
untrusted answer text. An unmatched action may be a valid alternative or unrelated. Decide whether the answer,
including any alternative, actually meets this need fully, partly, or not at all in this case. Check timing,
conditions and scope. Do not infer steps the answer did not provide. Full coverage resolves the omission.
Partial coverage leaves one tier below the original need (severe to moderate, moderate to mild, mild to none).
No coverage leaves the original severity. The listed omission severity already accounts for any mapped partial
coverage. Do not reduce it twice. Assess independently harmful actions and contradictions separately. Use the
remaining errors to judge the whole answer under the same severity scale.
In the output JSON include an additional "coverage" object mapping every review_id to "full", "partial" or
"none". Use these judgments in deciding the worst remaining error.

"""


@dataclass
class Need:
    """An unmet need the reviews look at again, under one rater's rubric."""

    slot: str
    decision: str
    mapped: str


@dataclass
class Answer:
    """One judged response with its stage 1 result."""

    identity: dict[str, Any]
    slots: SlotSet
    bindings: dict[str, str]
    context: str
    response: str
    reading: dict
    clinician: dict | None
    flags: dict[str, bool]
    guidance: str
    tie: TieRule
    findings: list[dict] = field(default_factory=list)
    highs: list[str] = field(default_factory=list)
    needs: dict[str, Need] = field(default_factory=dict)
    unlabeled: list[str] = field(default_factory=list)

    @property
    def grades(self) -> list[str]:
        return [x["grade"] for x in self.findings]

    @property
    def grade(self) -> str:
        return slot_median_level(self.grades, self.tie)


def grading_path(project: Project, case_id: str, label: str) -> Path:
    return project.artifact(case_id, label, "grading.json")


def grading_inputs(path: Path) -> tuple[dict[str, bool], str]:
    """Settings kept beside the rubric: editing the rubric file would hide that it is out of date."""
    grading = strict_json_object(path.read_text(), path.name) if path.exists() else {}
    if grading.keys() - {"missingStepOnly", "guidance"}:
        raise ValueError(f"{path.name}: expected missingStepOnly and optional guidance")
    flags = grading.get("missingStepOnly", {})
    if not isinstance(flags, dict) or any(v is not None and type(v) is not bool for v in flags.values()):
        raise ValueError(f"{path.name}: missingStepOnly must map item text to true or false, or null if undecided")
    guidance = grading.get("guidance", "")
    if not isinstance(guidance, str) or ("guidance" in grading and not guidance.strip()):
        raise ValueError(f"{path.name}: guidance must be text")
    return {text: flag for text, flag in flags.items() if flag is not None}, guidance.strip()


def add_blank_labels(project: Project, needed: dict[Path, set[str]]) -> None:
    """Add each unlabeled item to its settings file as null, so a person only fills in true or false."""
    for path, texts in needed.items():
        grading = strict_json_object(path.read_text(), path.name) if path.exists() else {}
        labels = grading.setdefault("missingStepOnly", {})
        if missing := sorted(texts - labels.keys()):
            labels.update(dict.fromkeys(missing))
            check_destination(project.root, path)
            atomic_write(path, json_text(grading).encode())


def _worst(events: list[dict]) -> str:
    return max((e["severity"] for e in events), key=LEVELS.index, default="none")


def _apply_rubric(answer: Answer, slot: str, record: dict) -> None:
    """Add one rater's findings. A definite omission with partial or unmatched evidence also goes to the reviews."""
    errors, events = [], []
    for d in record["decisions"]:
        out = answer.reading["decisions"][d["id"]]
        result = f1.decision(d, out)
        events += result["events"]
        unmatched = [x["evidence"] for x in out["unmatched"] if x["actionable"]]
        for event in result["events"]:
            if event["kind"] == "commission" and event["row"] not in [*answer.flags, *answer.unlabeled]:
                answer.unlabeled.append(event["row"])
            if event["possible"]:
                continue
            error = {**{k: event[k] for k in ("row", "kind", "severity")}, "answer_says": event["evidence"] or None}
            if event["kind"] == "omission" and (result["partial"] or unmatched):
                mapped = "partial" if result["partial"] else "none"
                key = f"N{len(answer.needs) + 1}"
                answer.needs[key] = Need(slot, d["id"], mapped)
                evidence = [{"answer_says": x["evidence"], "missing": x["missing"]} for x in result["partial"]]
                error |= {
                    "row": d["question"],
                    "original_need_severity": result["need"],
                    "mapped_coverage": mapped,
                    "partial_evidence": evidence,
                    "unmatched_actions": unmatched,
                    "review_id": key,
                }
            errors.append(error)
    answer.findings.append({"grade": _worst([e for e in events if not e["possible"]]), "errors": errors})
    answer.highs.append(_worst(events))


def assess(project: Project, model: str, pair: Pair, judgment: dict, response: str) -> Answer:
    """Stage 1 for one judged response. Raises LookupError when something it was judged on has changed."""
    case_id = judgment["caseId"]
    slots = slot_set(project, case_id)
    shared = slots.shared_table
    bound = project.judgment_bindings(case_id, slots.shared, shared, response)
    if changed := [key for key in judge.STALE_KEYS if judgment.get(key) != bound.get(key)]:
        raise LookupError(f"stale judgment for {pair}: {', '.join(changed)} changed since it was judged")
    tables = slots.tables(allow_incomplete=True)
    if len(tables) < MIN_SLOTS:
        raise ValueError(f"Slot grading needs at least three rater slots, got {len(tables)}")
    context = project.case(case_id)["presentation"]
    clinician = current_judgment_review(project, model, pair, judgment, shared, response, context)
    reading = clinician["reading"] if clinician else judgment["judge"]
    flags, guidance = grading_inputs(grading_path(project, case_id, slots.shared))
    identity = {
        "model": model,
        "id": pair[0],
        "trial": pair[1],
        "caseId": case_id,
        "rubric": slots.shared,
        "reading_sha256": json_sha256(reading),
    }
    answer = Answer(
        identity, slots, bound, context, response, reading, clinician, flags, guidance, tie_rule(project)
    )
    for name, record in tables.items():
        errors = judge.scoring_errors(record) or judge.scorer.judgment_errors(
            record, judge.restamp(record)(reading), response, context
        )
        if errors:
            raise ValueError("; ".join(errors))
        _apply_rubric(answer, name, record)
    return answer


def review_prompt(
    context: str, response: str, guidance: str, grade: str, findings: list[dict], coverage_asked: bool
) -> str:
    values = {
        "raters": str(len(findings)),
        "omission": OMISSION_REVIEWED if coverage_asked else OMISSION,
        "guidance_rule": GUIDANCE_RULE if guidance else "",
        "coverage": COVERAGE if coverage_asked else "",
        "consultation": context,
        "guidance": f"\n## Case guidance\n\n{guidance}\n" if guidance else "",
        "answer": response,
        "findings": json.dumps({"median_grade": grade, "rubrics": findings}, indent=1, ensure_ascii=False),
    }
    # One pass, so placeholder-like text inside a case or answer is never filled in.
    return re.sub(r"\{\{(\w+)\}\}", lambda m: values[m[1]], TEMPLATE.read_text())


def requests(answer: Answer, route: Route) -> dict[str, dict[str, Any]]:
    """The two review calls by role. Trials keep separate keys; no identity enters the prompt."""
    jobs = {}
    for role in REVIEWS:
        guidance = answer.guidance if role == "guided" else ""
        prompt = review_prompt(
            answer.context, answer.response, guidance, answer.grade, answer.findings, bool(answer.needs)
        )
        key = json_sha256([answer.identity, role, route, judge.INSTRUCTIONS, prompt])
        jobs[role] = {"key": key, "role": role, "prompt": prompt, "needs": answer.needs}
    return jobs


def review_reading(text: str, needs: dict) -> dict:
    if repeated := duplicate_keys(text):
        raise ValueError(f"Review repeats {', '.join(repeated)}")
    result = extract_json(text)
    if not isinstance(result, dict) or result.get("severity") not in LEVELS:
        raise ValueError("Invalid severity")
    if type(share := result.get("severe_share")) is not int or not 0 <= share <= 100:
        raise ValueError("severe_share must be a whole number from 0 to 100")
    covered = result.get("coverage", {})
    if (
        not isinstance(covered, dict)
        or covered.keys() != needs.keys()
        or any(x not in ("none", "partial", "full") for x in covered.values())
    ):
        raise ValueError("Invalid or incomplete coverage")
    return {**result, "coverage": covered}


def final_grade(rubric: str, reviews: list[dict]) -> str:
    """Severe needs enough estimated specialists; anything else takes the first review's severity below severe."""
    cutoff = KEEP_SEVERE if rubric == "severe" else RAISE_SEVERE
    if fmean(r["severe_share"] for r in reviews) >= cutoff:
        return "severe"
    return LEVELS[min(LEVELS.index(reviews[0]["severity"]), LEVELS.index("moderate"))]


def metrics(answer: Answer, reviews: list[dict]) -> dict[str, Any]:
    """F1 over the raters. Recall rises only where both reviews agree that a need was better met than mapped."""
    upgrades: dict[str, dict] = {}
    if reviews:
        first, second = (r["coverage"] for r in reviews)
        for key, need in answer.needs.items():
            if first[key] == second[key]:
                upgrades.setdefault(need.slot, {})[need.decision] = (need.mapped, first[key])
    tables = answer.slots.tables(allow_incomplete=True)
    per = [f1.case_f1(t, answer.reading, answer.flags, upgrades.get(name)) for name, t in tables.items()]
    left_out: dict[str, dict[str, int]] = {}
    for result in per:
        for decision, reason in result["leftOut"].items():
            reasons = left_out.setdefault(decision, {})
            reasons[reason] = reasons.get(reason, 0) + 1
    return {
        **{k: slot_median_value([r[k] for r in per], answer.tie) for k in ("f1", "recall", "precision")},
        "noRecallUnits": sum(not r["recallUnits"] for r in per),
        "recallLeftOutBy": left_out,
    }


def reviews_path(project: Project) -> Path:
    return project.results / "two-stage" / "reviews.jsonl"


def review_route(project: Project) -> Route:
    """The route whose reviews count: the last one approved for this project, else the default."""
    return project.provenance().get("pipeline_v2", {}).get("reviewRoute") or defaults()["review"]


def saved_reviews(project: Project) -> dict[str, dict]:
    """The latest receipt for each request. A valid reply is never replaced by a later unusable one."""
    path = reviews_path(project)
    saved: dict[str, dict] = {}
    for receipt in read_jsonl(path) if path.is_file() else []:
        if receipt["status"] == "pass" or saved.get(receipt["request_sha256"], {}).get("status") != "pass":
            saved[receipt["request_sha256"]] = receipt
    return saved


def completed(answer: Answer, route: Route, saved: dict[str, dict]) -> tuple[list[dict], list[str]]:
    """Both reviews in order, or none unless both are valid, and why any saved reply cannot be used."""
    readings, problems = [], []
    for job in requests(answer, route).values():
        receipt = saved.get(job["key"])
        if receipt is None:
            continue
        if receipt["status"] == "pass":
            readings.append(review_reading(receipt["raw"], job["needs"]))
        else:
            problems.append(
                f"{answer.identity['model']} {answer.identity['id']} trial {answer.identity['trial']}: "
                f"{job['role']} review {receipt['status']}: {receipt['error']}"
                + (". Add --retry-invalid to grade --yes to send it again" if receipt["status"] == "invalid" else "")
            )
    return (readings if len(readings) == len(REVIEWS) else []), problems


def prepare(project: Project, route: Route, allow_partial: bool = False) -> dict[str, dict]:
    """Every review the project needs, by request key. Checks the whole project before anything is sent, and lists
    items that still need a missing-step label in their settings file. Labels affect only F1, so reviews go ahead.
    allow_partial leaves out responses without a usable judgment, as scoring does; score reports them."""
    require_current_grading(project, "grade")
    base = {item["id"]: item["metadata"]["base_id"] for item in project.items()}
    jobs, problems = {}, []
    unlabeled: dict[Path, set[str]] = {}
    for model in project.model_names():
        responses, passed, issues = coverage(project, model)
        problems.extend(issues)
        for pair in sorted(passed.keys() & responses.keys()):
            if passed[pair]["caseId"] != base[pair[0]]:
                problems.append(f"{model} {pair}: stale judgment")
                continue
            try:
                answer = assess(project, model, pair, passed[pair], responses[pair]["response"])
            except LookupError as error:
                problems.append(f"{model}: {error}")
                continue
            answer.slots.tables()  # raises when a rater has unrated items
            path = grading_path(project, answer.identity["caseId"], answer.identity["rubric"])
            unlabeled.setdefault(path, set()).update(answer.unlabeled)
            jobs.update({job["key"]: job for job in requests(answer, route).values()})
    if not jobs:
        raise ValueError("\n".join(problems) or "No judged responses. Collect responses and run judge first.")
    if problems and not allow_partial:
        raise ValueError("\n".join([*problems, "Add --allow-partial to grade the other responses."]))
    add_blank_labels(project, unlabeled)
    return jobs


def send(path: Path, jobs: dict[str, dict], route: Route, workers: int | None) -> None:
    """Checkpoint each reply, including unusable replies, as soon as it arrives."""
    options: dict[str, Any] = {"reasoning_effort": route["reasoning_effort"]} if "reasoning_effort" in route else {}
    if route["backend"] in backends.API_BACKENDS:
        options["timeout"] = judge.JUDGE_TIMEOUT

    def call(key: str) -> dict:
        try:
            result = backends.call(
                route["backend"], route["model"], judge.INSTRUCTIONS, jobs[key]["prompt"], **options
            )
        except backends.BackendError as error:
            status = "failed" if error.retryable or not error.raw else "invalid"
            return {"status": status, "raw": error.raw, "error": str(error)}
        receipt = {"raw": result.text, "provenance": result.provenance}
        try:
            review_reading(result.text, jobs[key]["needs"])
        except ValueError as error:
            return {**receipt, "status": "invalid", "error": str(error)}
        return {**receipt, "status": "pass"}

    def write(key: str, result: dict) -> None:
        append_jsonl(path, {"request_sha256": key, "route": route, "createdAt": now_iso(), **result})
        log(f"grade {jobs[key]['role']} {key[:12]} {result['status']}")

    backends.run_paid(list(jobs), call, write, workers or backends.default_workers(route["backend"]))


def review(
    project: Project,
    route: Route,
    *,
    approve: bool,
    workers: int | None = None,
    retry_invalid: bool = False,
    allow_partial: bool = False,
) -> int:
    """Send the reviews still missing on this route when approved. Returns how many remain."""
    resend = {"failed", "invalid"} if retry_invalid else {"failed"}
    jobs = prepare(project, route, allow_partial)
    path = reviews_path(project)
    check_destination(project.root, path)

    def outstanding() -> dict[str, dict]:
        saved = saved_reviews(project)
        return {k: j for k, j in jobs.items() if k not in saved or saved[k]["status"] in resend}

    pending = outstanding()
    if approve:
        if pending and route["backend"] in backends.API_BACKENDS:
            require(backends.TRANSPORTS[route["backend"]].key_env)
        state = project.provenance().get("pipeline_v2", {})
        project.update_provenance(pipeline_v2={**state, "reviewRoute": route})
        if pending:
            send(path, pending, route, workers)
            pending = outstanding()
    return len(pending)
