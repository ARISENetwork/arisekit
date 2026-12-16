"""Score a bound finite-answer question."""
from __future__ import annotations
import unicodedata
from typing import Any
from arisekit.scorer import BaseScorer
from arisekit.types import BenchmarkItem, Metric, RunResult

TASK_SCHEMA = "arisekit.image-task.v1"
PROFILES = {
    "classification": {"metric": "classification_accuracy", "output": "one class label"},
    "closed-vqa": {"metric": "closed_vqa_accuracy", "output": "one of the supplied answer choices"},
}


def normalized(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split()).rstrip(".?!")


class ImageAnswerScorer(BaseScorer):
    """Strict finite-answer scoring, with explicit invalid and missing denominators."""
    rescore_safe = True

    def configuration(self):
        return {"kind": "image-answer", "schema_version": TASK_SCHEMA}

    def score_response(self, item: BenchmarkItem, result: RunResult) -> dict[str, Any]:
        if item.metadata.get("image_task_schema") != TASK_SCHEMA or item.metadata.get("profile") not in PROFILES:
            raise ValueError("An image answer scorer requires a bound finite-answer task")
        choices = item.metadata["choices"]
        expected = normalized(str(item.ground_truth))
        if expected not in {normalized(value) for value in choices}:
            raise ValueError("Reference differs from the bound answer vocabulary")
        if result.error or result.response is None or not str(result.response).strip():
            return {"correct": 0, "valid": False, "missing": True, "error": result.error}
        answer = normalized(str(result.response))
        valid = answer in {normalized(value) for value in choices}
        return {"correct": int(valid and answer == expected), "valid": valid, "missing": False, "error": None}

    def score_item(self, item, responses):
        scored = [self.score_response(item, response) for response in responses]
        if not scored:
            return []
        metric = PROFILES[item.metadata["profile"]]["metric"]
        return [Metric(metric, sum(row["correct"] for row in scored) / len(scored), n=len(scored)),
                Metric("invalid_output", sum(not row["valid"] for row in scored) / len(scored), n=len(scored))]
