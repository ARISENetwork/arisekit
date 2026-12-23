"""Case perturbations, ported from the NOHARM study (skills/perturb-cases/SOURCE.md).

Three steps. `generate_candidates` asks a model for 20 candidate changes to each case's Task that should leave its
Solution unchanged. People then choose which candidates to keep and list them in `perturbations/selections.csv`.
`apply_selections` has the same model rewrite the Task once per chosen candidate and writes one record per variant,
in the study's dataset format, plus the unchanged baseline.

Every call is paid or uses a subscription, so callers show the plan and get approval first. Failed attempts are kept
under `failed/` and never used; a rerun retries only what is missing. A stored result whose inputs changed is refused.
"""
from __future__ import annotations

import csv
import io
import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import uuid4

from arisekit.common.files import atomic_write, check_destination
from arisekit.common.hashing import sha256
from arisekit.common.jsonio import json_text, read_json
from arisekit.common.logs import log, now_iso

from pipeline import backends
from pipeline.backends import Route, default_workers, run_paid
from pipeline.e2e.project import Project
from pipeline.skillrun import call_json, skill_file

SKILL = "perturb-cases"
STUDY_ROUTE: Route = {"backend": "openrouter", "model": "anthropic/claude-opus-4.6"}
EXPECTED = 20  # candidates asked for per case
ATTEMPTS = 2  # the study's attempts per call: an error, or a candidate count other than EXPECTED, gets one more
CANDIDATE_WORKERS = 8  # the study's concurrency for candidates
SELECTION_COLUMNS = ("CaseId", "PerturbationId", "Category", "Description")
RECORD_KEYS = ("id", "base_id", "perturb_id", "n_perturbs", "candidate_id", "category", "description", "presentation")


# Layout
def folder(project: Project) -> Path:
    return project.root / "perturbations"


def candidates_path(project: Project, case_id: str) -> Path:
    return folder(project) / "candidates" / f"{case_id}.json"


def candidates_csv(project: Project) -> Path:
    return folder(project) / "candidates.csv"


def selections_csv(project: Project) -> Path:
    return folder(project) / "selections.csv"


def variant_path(project: Project, variant_id: str) -> Path:
    return folder(project) / "variants" / f"{variant_id}.json"


def receipt_path(project: Project, variant_id: str) -> Path:
    return folder(project) / "variants" / "receipts" / f"{variant_id}.json"


def _write(project: Project, path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    check_destination(project.root, path)
    atomic_write(path, text.encode())


def _keep_failure(project: Project, path: Path, record: dict[str, Any]) -> Path:
    """A failed result goes to failed/<name>.<time>.<random id>.json beside where a passing one would go."""
    stamp = now_iso("seconds").replace(":", "")
    failed = path.parent / "failed" / f"{path.stem}.{stamp}.{uuid4().hex[:8]}.json"
    project.write_new(failed, record)
    return failed


def _route_kwargs(route: Route) -> dict[str, Any]:
    return {"reasoning_effort": route["reasoning_effort"]} if "reasoning_effort" in route else {}


# Candidates
def candidates_prompt(case: dict[str, str]) -> str:
    """perturb.md with the case filled in, the study's way: the first {case_text}, then the first {recommendations}."""
    template = skill_file(SKILL, "perturb.md").read_text()
    return template.replace("{case_text}", case["presentation"], 1).replace(
        "{recommendations}", case["recommendations"], 1)


def _candidates_identity(project: Project, case_id: str, route: Route) -> dict[str, Any]:
    return {"promptSha256": sha256(candidates_prompt(project.case(case_id))),
            "schemaSha256": sha256(skill_file(SKILL, "schema.json").read_text()), "route": route}


def candidates_plan(project: Project, case_ids: list[str] | None, route: Route) -> list[str]:
    """Cases still without candidates. A case whose candidates were made from other inputs is refused."""
    known = [item["id"] for item in project.items()]
    if unknown := sorted(set(case_ids or []) - set(known)):
        raise ValueError(f"cases not in the project: {unknown}")
    planned = []
    for case_id in dict.fromkeys(case_ids or known):
        path = candidates_path(project, case_id)
        if not path.exists():
            planned.append(case_id)
            continue
        stored = read_json(path)
        if {key: stored.get(key) for key in ("promptSha256", "schemaSha256", "route")} != _candidates_identity(
                project, case_id, route):
            raise ValueError(f"{case_id}: stored candidates were made from another case text, prompt, or route; "
                             "use a new project")
    return planned


def generate_one(project: Project, case_id: str, route: Route) -> dict[str, Any]:
    """Up to two attempts, as in the study. The second attempt's candidates are kept whatever their count."""
    schema = read_json(skill_file(SKILL, "schema.json"))
    prompt = candidates_prompt(project.case(case_id))
    attempts: list[dict[str, Any]] = []
    candidates = None
    for attempt in range(1, ATTEMPTS + 1):
        outcome = call_json(route["backend"], route["model"], "", prompt, schema, provenance={"skill": SKILL},
                            json_schema=schema, max_retries=0, **_route_kwargs(route))
        count = len(outcome.output["wrapper"]) if outcome.status == "pass" else None
        attempts.append({"status": outcome.status, "errors": outcome.errors, "count": count, "raw": outcome.raw,
                         "provenance": outcome.provenance})
        if outcome.status != "pass":
            log(f"{case_id}: attempt {attempt} failed: {outcome.errors}")
            continue
        if count != EXPECTED and attempt < ATTEMPTS:
            log(f"{case_id}: expected {EXPECTED} candidates, got {count}; trying again")
            continue
        candidates = [{"id": n, "category": c["category"], "description": c["description"]}
                      for n, c in enumerate(outcome.output["wrapper"], 1)]  # renumbered 1..N
        break
    return {"caseId": case_id, "status": "pass" if candidates is not None else "failed", "expected": EXPECTED,
            "count": None if candidates is None else len(candidates), "candidates": candidates,
            **_candidates_identity(project, case_id, route), "createdAt": now_iso(), "attempts": attempts}


def write_candidates_csv(project: Project) -> Path:
    """Every passing case's candidates in the selection sheet's columns, for people to choose from."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(SELECTION_COLUMNS)
    for path in sorted((folder(project) / "candidates").glob("*.json")):
        record = read_json(path)
        for c in record["candidates"]:
            writer.writerow((record["caseId"], c["id"], c["category"], c["description"]))
    path = candidates_csv(project)
    _write(project, path, "\ufeff" + out.getvalue())  # so Excel reads it as UTF-8
    return path


def generate_candidates(project: Project, case_ids: list[str] | None, route: Route,
                        workers: int | None = None) -> list[dict[str, Any]]:
    """Candidates for every planned case. Passing records go to candidates/<ID>.json, failed ones to failed/."""
    planned = candidates_plan(project, case_ids, route)
    results: list[dict[str, Any]] = []

    def write(case_id: str, record: dict[str, Any]) -> None:
        path = candidates_path(project, case_id)
        if record["status"] == "pass":
            _write(project, path, json_text(record))
            log(f"{case_id}: {record['count']} candidates")
        else:
            log(f"{case_id}: failed after {ATTEMPTS} attempts; kept at {_keep_failure(project, path, record)}")
        results.append(record)

    run_paid(planned, lambda case_id: generate_one(project, case_id, route), write,
             workers or min(CANDIDATE_WORKERS, default_workers(route["backend"])))
    write_candidates_csv(project)
    return results


# Selections and rewrites
def read_selections(project: Project, path: Path) -> dict[str, list[dict[str, Any]]]:
    """selections.csv by case: each case's rows sorted by candidate number and given perturb_id 0..N-1."""
    with path.open(newline="", encoding="utf-8-sig") as handle:  # Excel adds a byte order mark
        reader = csv.DictReader(handle)
        if missing := [c for c in SELECTION_COLUMNS if c not in (reader.fieldnames or [])]:
            raise ValueError(f"{path}: missing columns {missing}; expected {list(SELECTION_COLUMNS)}")
        rows = list(reader)
    known = {item["id"] for item in project.items()}
    selections: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        case_id = row["CaseId"]
        if case_id not in known:
            raise ValueError(f"{path}: case {case_id!r} is not in the project")
        selections.setdefault(case_id, []).append({"candidate_id": int(row["PerturbationId"]),
                                                   "category": row["Category"], "description": row["Description"]})
    for case_id, chosen in selections.items():
        ids = [c["candidate_id"] for c in chosen]
        if len(set(ids)) != len(ids):
            raise ValueError(f"{path}: case {case_id} selects a candidate more than once")
        chosen.sort(key=lambda c: c["candidate_id"])
        for perturb_id, c in enumerate(chosen):
            c["perturb_id"] = perturb_id
    return selections


def rewrite_prompt(description: str, presentation: str) -> str:
    """perturb_vignette.md filled in the study's way: every {perturbation_description}, then every
    {original_vignette}."""
    template = skill_file(SKILL, "perturb_vignette.md").read_text()
    return template.replace("{perturbation_description}", description).replace("{original_vignette}", presentation)


def _record(case_id: str, n_perturbs: int, chosen: dict[str, Any] | None, presentation: str | None) -> dict[str, Any]:
    """A variant record in the study's dataset format; chosen=None is the baseline."""
    if chosen is None:
        values = (case_id, case_id, None, n_perturbs, None, "baseline", None, presentation)
    else:
        values = (f"{case_id}-{chosen['perturb_id']}", case_id, chosen["perturb_id"], n_perturbs,
                  chosen["candidate_id"], chosen["category"], chosen["description"], presentation)
    return dict(zip(RECORD_KEYS, values, strict=True))


def apply_plan(project: Project, selections: dict[str, list[dict[str, Any]]],
               route: Route) -> list[dict[str, Any]]:
    """Variants without a record, baselines first per case. A stored variant made from other inputs is refused."""
    planned = []
    for case_id, chosen_rows in selections.items():
        presentation = project.case(case_id)["presentation"]
        for chosen in [None, *chosen_rows]:
            job = {"record": _record(case_id, len(chosen_rows), chosen, None),
                   "prompt": None if chosen is None else rewrite_prompt(chosen["description"], presentation),
                   "presentation": presentation}
            variant_id = job["record"]["id"]
            path = variant_path(project, variant_id)
            if not path.exists():
                planned.append(job)
                continue
            stored = read_json(path)
            same = {**stored, "presentation": None} == job["record"]
            if chosen is None:
                same = same and stored["presentation"] == presentation
            else:
                receipt = read_json(receipt_path(project, variant_id))
                same = same and receipt["promptSha256"] == sha256(job["prompt"]) and receipt["route"] == route
            if not same:
                raise ValueError(f"{variant_id}: stored variant was made from another case text, selection, prompt, "
                                 "or route; use a new project")
    return planned


def apply_one(job: dict[str, Any], route: Route,
              sleep: Callable[[float], None] = time.sleep) -> dict[str, Any]:
    """The baseline copies the Task without a call. A rewrite gets up to two attempts, as in the study; the
    trimmed reply is the new Task."""
    record = dict(job["record"])
    if job["prompt"] is None:
        record["presentation"] = job["presentation"]
        return {"record": record, "receipt": {"id": record["id"], "status": "pass", "call": None,
                                              "createdAt": now_iso()}}
    attempts: list[dict[str, Any]] = []
    for attempt in range(1, ATTEMPTS + 1):
        try:
            result = backends.call(route["backend"], route["model"], "", job["prompt"], max_retries=0,
                                   **_route_kwargs(route))
        except backends.BackendError as error:
            attempts.append({"error": str(error), "raw": error.raw})
            if attempt < ATTEMPTS:
                sleep(2)
            continue
        record["presentation"] = result.text.strip()
        attempts.append({"provenance": result.provenance, "raw": result.text})
        break
    passed = record["presentation"] is not None
    receipt = {"id": record["id"], "status": "pass" if passed else "failed", "route": route,
               "promptSha256": sha256(job["prompt"]), "presentationSha256": sha256(job["presentation"]),
               "templateSha256": sha256(skill_file(SKILL, "perturb_vignette.md").read_text()),
               "createdAt": now_iso(), "attempts": attempts}
    return {"record": record if passed else None, "receipt": receipt}


def apply_selections(project: Project, selections_file: Path, route: Route,
                     workers: int | None = None) -> list[dict[str, Any]]:
    """Every planned variant. Records go to variants/<id>.json exactly as in the study's dataset, receipts to
    variants/receipts/; failed rewrites are kept under variants/receipts/failed/ and write no record."""
    planned = apply_plan(project, read_selections(project, selections_file), route)
    receipts: list[dict[str, Any]] = []

    def write(job: dict[str, Any], outcome: dict[str, Any]) -> None:
        variant_id = job["record"]["id"]
        receipt = outcome["receipt"]
        if outcome["record"] is None:
            log(f"{variant_id}: failed after {ATTEMPTS} attempts; kept at "
                f"{_keep_failure(project, receipt_path(project, variant_id), receipt)}")
        else:
            _write(project, receipt_path(project, variant_id), json_text(receipt))
            _write(project, variant_path(project, variant_id), json.dumps(outcome["record"], indent=2))
            log(f"{variant_id}: {len(outcome['record']['presentation'])} chars")
        receipts.append(receipt)

    run_paid(planned, lambda job: apply_one(job, route), write, workers or default_workers(route["backend"]))
    return receipts
