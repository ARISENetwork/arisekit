"""Score agent trajectories with a caller-supplied template and criteria."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from arisekit.client import ModelClient
from arisekit.common.jsonio import outer_json_object
from arisekit.judges import _format_case
from arisekit.judges.base import ModelJudge
from arisekit.scorer import _response_text
from arisekit.types import BenchmarkItem, Metric, RunResult, Trajectory


@dataclass
class _Criterion:
    """One normalized rubric criterion the judge scores against."""

    name: str
    weight: float
    scale: str
    guidance: str


def _to_criterion(spec: dict[str, Any]) -> _Criterion:
    """Coerce a user criterion dict into a normalized _Criterion."""
    return _Criterion(
        name=str(spec["name"]),
        weight=float(spec.get("weight", 1.0)),
        scale=str(spec.get("scale", "1-5")),
        guidance=str(spec.get("guidance", "")),
    )


def _render_criteria(criteria: list[_Criterion]) -> str:
    lines = [
        f'- "{c.name}" (scale: {c.scale}, weight: {c.weight}): {c.guidance}'.rstrip()
        for c in criteria
    ]
    return "\n".join(lines)


def _as_trajectory(response: Any) -> Trajectory | None:
    """Return the Trajectory backing a response, or None for plain text."""
    if isinstance(response, Trajectory):
        return response
    if isinstance(response, dict) and response.get("kind") == "trajectory":
        return Trajectory.from_dict(response)
    return None


def _summarize_trajectory(response: Any, *, limit: int = 800) -> str:
    """Serialize every turn (role and bounded content) for the judge."""
    trajectory = _as_trajectory(response)
    if trajectory is None or not trajectory.turns:
        return "(no trajectory recorded)"
    lines: list[str] = []
    for turn in trajectory.turns:
        if isinstance(turn.content, str):
            raw = turn.content
        else:
            raw = json.dumps(turn.content, default=str, sort_keys=True)
        if len(raw) > limit:
            raw = raw[:limit] + "..."
        lines.append(f"[{turn.role}] {raw}")
    return "\n".join(lines)


def _normalize(value: Any, scale: str) -> float | None:
    """Normalize one judge score to 0..1, or None if unusable.

    Pass-fail accepts "pass"/"fail" strings, booleans, or a 1 to 5 number
    (strict: only a clean 5 counts as a pass, mirroring the anchored prompt).
    A 1-to-5 criterion clamps to range and maps via ``(s - 1) / 4``.
    """
    if scale == "pass-fail":
        if isinstance(value, str):
            token = value.strip().lower()
            if token in ("pass", "passed", "yes", "true"):
                return 1.0
            if token in ("fail", "failed", "no", "false"):
                return 0.0
            try:
                num = float(token)
            except ValueError:
                return None
            return 1.0 if num >= 5 else 0.0
        if isinstance(value, bool):
            return 1.0 if value else 0.0
        try:
            num = float(value)
        except (TypeError, ValueError):
            return None
        return 1.0 if num >= 5 else 0.0

    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    clamped = max(1.0, min(5.0, num))
    return (clamped - 1.0) / 4.0


def _parse_trajectory_scores(text: str, criteria: list[_Criterion]) -> dict[str, float]:
    """Pull a {criterion_name: normalized_score} dict out of judge text."""
    payload = outer_json_object(text) if text else None
    if not isinstance(payload, dict):
        return {}
    out: dict[str, float] = {}
    for c in criteria:
        if c.name not in payload:
            continue
        norm = _normalize(payload[c.name], c.scale)
        if norm is not None:
            out[c.name] = norm
    return out


class TrajectoryJudge(ModelJudge):
    """Anchored rubric judge for agentic (trajectory) responses.

    Each successful trial is shown the case, the trajectory (tool calls and
    results), and the final answer, then scored on every criterion. Per
    criterion the normalized scores average across trials into one metric
    (category "overall"). An additional "overall" metric is the weighted mean
    of the per-criterion averages by criterion weight. Errored trials are
    skipped, so ``n`` on the overall metric reports the count of graded trials.
    """

    call_id_prefix = "trajectory-judge"

    def __init__(
        self,
        *,
        judge_model: str,
        criteria: list[dict[str, Any]],
        prompt_template: str,
        client: ModelClient | None = None,
        temperature: float | None = 0.0,
    ):
        parsed = [_to_criterion(c) for c in criteria]
        super().__init__(judge_model=judge_model, client=client, temperature=temperature)
        self._criteria = parsed
        self.prompt_template = prompt_template

    def _judge(self, item: BenchmarkItem, r: RunResult) -> dict[str, float]:
        prompt = self.prompt_template.format(
            case=_format_case(item),
            trajectory=_summarize_trajectory(r.response),
            answer=_response_text(r),
            criteria=_render_criteria(self._criteria),
        )
        # A single failed judge call yields no scores for this trial; the
        # remaining trials still contribute to the averages.
        return _parse_trajectory_scores(self._ask(item, prompt), self._criteria)

    def score_item(self, item: BenchmarkItem, responses: list[RunResult]) -> list[Metric]:
        per_crit: dict[str, list[float]] = {c.name: [] for c in self._criteria}
        graded = 0
        for r in responses:
            if r.error is not None:
                continue
            graded += 1
            scores = self._judge(item, r)
            for c in self._criteria:
                if c.name in scores:
                    per_crit[c.name].append(scores[c.name])

        metrics: list[Metric] = []
        weighted_sum = 0.0
        total_weight = 0.0
        for c in self._criteria:
            values = per_crit[c.name]
            avg = sum(values) / len(values) if values else 0.0
            metrics.append(Metric(c.name, avg, category="overall", n=len(values)))
            if values:
                weighted_sum += avg * c.weight
                total_weight += c.weight

        overall = weighted_sum / total_weight if total_weight > 0 else 0.0
        metrics.append(Metric("overall", overall, category="overall", n=graded))
        return metrics


__all__ = ["TrajectoryJudge"]
