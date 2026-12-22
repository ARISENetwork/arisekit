"""Severity-weighted precision and recall with independent, item-level coverage review."""

from __future__ import annotations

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


def recall_unit(d: dict, out: dict) -> tuple[float, float] | None:
    """(weight, credit) for one criterion, or None when excluded."""
    need = scorer.omission_item(d)["harm"]
    if need == "none":
        return None
    state = out["applicability"]["state"]
    if state != "applicable":
        return None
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
) -> dict[str, float]:
    """Score one rubric after the harmful items have been checked."""
    rn = rd = pn = pd = 0.0
    for d in case["decisions"]:
        out = reading["decisions"][d["id"]]
        unit = recall_unit(d, out)
        if unit is not None:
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
    return {"recall": r, "precision": p, "f1": 2 * p * r / (p + r) if p + r else 0.0}
