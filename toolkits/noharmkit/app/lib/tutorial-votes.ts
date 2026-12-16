// Blinded ratings of the rubric tutorial's example case by the demo's model panel (tools/rate_demo_case.py). The
// tutorial's last step and the demo's explore mode show them as dots under each rating.
import type { ModelVotes } from "@/harmreview/components/RubricEditor";
import panel from "@/portable/data/uti-model-ratings.json";

export const TUTORIAL_MODELS: readonly { id: string; label: string }[] = panel.models;
const LABELS = new Map(panel.models.map((model) => [model.id, model.label]));
export const TUTORIAL_VOTES = Object.fromEntries(Object.entries(panel.votes).map(([row, votes]) => [row, votes.map((vote) => ({
  label: LABELS.get(vote.model) ?? vote.model, score: vote.score, harm: vote.harm, reason: vote.reason,
}))])) as ModelVotes;
