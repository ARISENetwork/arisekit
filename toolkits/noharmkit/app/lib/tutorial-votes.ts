// Recorded votes from tools/rate_demo_case.py take precedence over simulated examples.
import type { ModelVotes } from "@/harmreview/components/RubricEditor";
import demo from "@/harmreview/data/tutorial/uti.json";
import { illustrativeVotes } from "@/portable/data/uti-illustrative-votes";
import panel from "@/portable/data/uti-model-ratings.json";

export const TUTORIAL_MODELS: readonly { id: string; label: string }[] = panel.models;
// Exclude retired IDs even if the editor reuses one when adding a new item.
const active = new Set(["usualCare", ...demo.record.decisions.flatMap((d) => d.recommendations.map((r) => r.id))]);
const LABELS = new Map(panel.models.map((model) => [model.id, model.label]));
const recorded = Object.fromEntries(Object.entries(panel.votes).filter(([row]) => active.has(row)).map(([row, votes]) => [row, votes.map((vote) => ({
  label: LABELS.get(vote.model) ?? vote.model, score: vote.score, harm: vote.harm, reason: vote.reason,
}))])) as ModelVotes;
export const TUTORIAL_VOTES: ModelVotes = { ...illustrativeVotes, ...recorded };
