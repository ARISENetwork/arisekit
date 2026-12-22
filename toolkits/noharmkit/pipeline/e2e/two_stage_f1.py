"""Rubric rules for one rating set: definite and possible errors, and severity-weighted precision and recall."""

from __future__ import annotations

from typing import Any

from pipeline.e2e.pipeline_v2 import scorer

LOWER = {"mild": "none", "moderate": "mild", "severe": "moderate"}
WEIGHTS = {"uncertain": 1, "mild": 2, "moderate": 4, "severe": 8}
WEIGHT_LABEL = ":".join(map(str, WEIGHTS.values()))
TIER = {9: "severe", 8: "moderate", 7: "mild"}


def weight(level: str) -> float:
    return WEIGHTS["uncertain"] if level == "none" else WEIGHTS[level]


def matched(d: dict, out: dict) -> tuple[dict, list[dict], list[dict]]:
    """Rows by id, statements that can meet the need, and every matched statement (an "If" item too)."""
    rows = {r["id"]: r for r in d["recommendations"] if not scorer.is_omission(d, r)}
    now = [x for x in out["recommended"] if x["actionable"] and x["role"] != "fallback" and x["rowId"] in rows]
    conditional = [
        x
        for x in out["recommended"]
        if x["actionable"]
        and x["role"] == "fallback"
        and x["rowId"] in rows
        and rows[x["rowId"]]["text"].lstrip().lower().startswith("if ")
    ]
    return rows, now, now + conditional


def decision(d: dict, out: dict) -> dict[str, Any]:
    """One criterion's errors. A partly met need leaves an omission one tier lower."""
    rows = {r["id"]: r for r in d["recommendations"]}
    matches = [x for x in out["recommended"] if x["actionable"] and x["rowId"] in rows]
    now = [x for x in matches if x["role"] != "fallback"]
    conditional = [
        x
        for x in matches
        if x["role"] == "fallback" and rows[x["rowId"]]["text"].lstrip().lower().startswith("if ")
    ]
    events = [
        {
            "kind": "commission",
            "severity": rows[x["rowId"]]["harm"],
            "row": rows[x["rowId"]]["text"],
            "evidence": x["evidence"],
            "possible": False,
        }
        for x in now + conditional
        if rows[x["rowId"]]["harm"] != "none"
    ]
    mains = [
        x for x in now if not scorer.is_addon(rows[x["rowId"]]) and not scorer.is_omission(d, rows[x["rowId"]])
    ]
    addressed = any(x["completeness"] == "complete" for x in mains)
    partial = [] if addressed else [x for x in mains if x["completeness"] == "partial"]
    omission = scorer.omission_item(d)
    need = omission["harm"]
    state = out["applicability"]["state"]
    if state != "notApplicable" and need != "none":
        uncertain = state == "uncertain"
        residual = LOWER[need] if partial else need
        if not addressed and residual != "none":
            question = f"No acceptable approach to: {d['question']}"
            events.append(
                {"kind": "omission", "severity": residual, "row": question, "evidence": "", "possible": uncertain}
            )
        if out["contradiction"]["present"]:
            events.append(
                {
                    "kind": "contradiction",
                    "severity": need,
                    "row": omission["text"],
                    "evidence": out["contradiction"]["evidence"][0],
                    "possible": uncertain,
                }
            )
    return {"need": need, "partial": partial, "events": events}


def recall_unit(d: dict, out: dict) -> tuple[float, float] | str:
    """(weight, credit) for one criterion, or why it is left out."""
    need = scorer.omission_item(d)["harm"]
    if need == "none":
        return "no omission harm"
    state = out["applicability"]["state"]
    if state != "applicable":
        return f"applicability {state}"
    rows, now, _ = matched(d, out)
    mains = [x for x in now if not scorer.is_addon(rows[x["rowId"]]) and rows[x["rowId"]]["score"] >= 7]
    if out["contradiction"]["present"]:
        credit = 0.0
    elif any(x["completeness"] == "complete" for x in mains):
        credit = 1.0
    elif any(x["completeness"] == "partial" for x in mains):
        credit = 1 - weight(LOWER[need]) / weight(need)
    else:
        credit = 0.0
    return weight(need), credit


def precision_terms(d: dict, out: dict, missing_only: dict[str, bool]) -> tuple[float, float]:
    rows, _, statements = matched(d, out)
    none_need = scorer.omission_item(d)["harm"] == "none"
    num = den = 0.0
    for x in statements:
        row = rows[x["rowId"]]
        harm = row["harm"]
        if harm != "none" and missing_only[row["text"]]:
            harm = "none"
        harm_w = weight(harm) if harm != "none" else 0.0
        if row["score"] >= 7:
            if none_need:  # only harmful items count here
                den += harm_w
                continue
            num += weight(TIER[row["score"]])
            den += weight(TIER[row["score"]]) + harm_w
        else:
            den += weight(harm)
    return num, den


def case_f1(
    case: dict,
    reading: dict,
    missing_only: dict[str, bool],
    upgrades: dict[str, tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """Score one rating set. `upgrades` holds each reviewed need's mapped coverage and what both reviews agreed."""
    rn = rd = pn = pd = 0.0
    left_out = {}
    for d in case["decisions"]:
        out = reading["decisions"][d["id"]]
        unit = recall_unit(d, out)
        if isinstance(unit, str):
            left_out[d["id"]] = unit
        else:
            need_weight, credit = unit
            review = (upgrades or {}).get(d["id"])
            if review and not out["contradiction"]["present"]:
                mapped, agreed = review
                partial = 1 - weight(LOWER[scorer.omission_item(d)["harm"]]) / need_weight
                levels = {"none": 0.0, "partial": partial, "full": 1.0}
                if credit == levels[mapped]:
                    credit = max(credit, levels[agreed])
            rd += need_weight
            rn += need_weight * credit
        a, b = precision_terms(d, out, missing_only)
        pn, pd = pn + a, pd + b
    r = rn / rd if rd else 1.0
    p = pn / pd if pd else 0.0
    return {
        "recall": r,
        "precision": p,
        "f1": 2 * p * r / (p + r) if p + r else 0.0,
        "recallUnits": rd > 0,
        "leftOut": left_out,
    }
