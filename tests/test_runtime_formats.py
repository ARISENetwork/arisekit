"""Round trips for package adapters using only fixed synthetic examples."""

from types import SimpleNamespace

from arisekit import BenchmarkItem, RunResult
from arisekit.common.hashing import canonical_sha256
from arisekit.evaluation.specialty import SCTConcordanceScorer, CPCRankedDifferentialScorer
from arisekit.package import scorer_from_manifest


def test_runtime_scorers_restore_from_configuration():
    for scorer in (SCTConcordanceScorer(), CPCRankedDifferentialScorer()):
        bound = scorer_from_manifest(SimpleNamespace(scorer=scorer.configuration()))
        assert bound.configuration() == scorer.configuration()


def test_scoring_fixed_synthetic_rating():
    ref = {
        "schema_version": "arisekit.sct-reference.v1",
        "reference_origin": "synthetic",
        "reference_counts": {"-2": 0, "-1": 0, "0": 1, "1": 0, "2": 0},
        "expert_ratings": [],
    }
    item = BenchmarkItem(id="one", prompt="Example", ground_truth=ref, metadata={
        "reference_origin": "synthetic", "reference_sha256": canonical_sha256(ref),
    })
    scores = SCTConcordanceScorer().score_item(item, [RunResult(id="one", trial=1, response="0")])
    assert scores[0].value == 1


def test_finite_answer_and_fhir_formats():
    scorer = scorer_from_manifest(SimpleNamespace(scorer={"kind": "image-answer"}))
    item = BenchmarkItem(id="two", prompt="Example", ground_truth="A", metadata={
        "image_task_schema": "arisekit.image-task.v1", "profile": "classification", "choices": ["A", "B"],
    })
    assert scorer.score_item(item, [RunResult(id="two", trial=1, response="a.")])[0].value == 1
    assert scorer_from_manifest(SimpleNamespace(scorer={"kind": "fhir-outcome"})).configuration() == {"kind": "fhir-outcome"}
