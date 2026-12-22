import assert from "node:assert/strict";
import test from "node:test";

import { scoreProvenance, scoreReasons, scoreTiles } from "../lib/text-v2-score-summary";
import type { TextV2Score } from "../lib/text-v2-results";
import { eachCase } from "./cases";

// A made-up score with five criteria (C2 to C6) and three rater slots.
const COUNTED = { C6: { "no omission harm": 3 }, C4: { "applicability notApplicable": 3 } };
const luna = {
  freeze: "pipeline-v2", scorer: "two-stage", worstError: "moderate", worstErrorBounds: ["moderate", "moderate"], provisional: false, spread: ["severe", "severe"],
  f1: 0.9, recall: 1, precision: 0.8, rubricGrade: "severe", rubricMetrics: { f1: 0.7, recall: 0.6, precision: 0.8 }, noRecallUnits: 0, recallLeftOutBy: COUNTED,
  reading: "judge", complete: true, final: true, slotCount: 3, reviewStatus: "complete", missingStepLabels: [],
  reviews: [{ severity: "moderate", severe_share: 40, coverage: {} }, { severity: "mild", severe_share: 30, coverage: {} }],
  slots: [{ id: "model:sol", kind: "model", family: "sol" }, { id: "model:gemini", kind: "model", family: "gemini" }, { id: "model:opus", kind: "model", family: "opus" }],
  models: { judge: { backend: "openrouter", model: "openai/gpt-6.1-sol" }, review: { backend: "openai", model: "gpt-6.1-sol", reasoning_effort: "high" } },
} as unknown as TextV2Score;
const pending = { ...luna, worstError: "severe", worstErrorBounds: ["severe", "severe"], f1: 0.7, recall: 0.6, final: false, reviewStatus: "pending", reviews: [], models: { ...luna.models, review: null } } as TextV2Score;
const CRITERIA = ["C2", "C3", "C4", "C5", "C6"].map(id => ({ id, question: `${id} question` }));

const LEFT_OUT: Array<{ label: string; score: TextV2Score; recallNote: string | undefined; tiles?: ReturnType<typeof scoreTiles>; reasons: (reasons: ReturnType<typeof scoreReasons>) => void }> = [
  { label: "a final score says what the reviews changed and names each criterion left out", score: luna, recallNote: "3 of 5 criteria counted",
    tiles: [
      { label: "Worst error", value: "Moderate" },
      { label: "F1", value: "0.900" },
      { label: "Recall", value: "1.000", note: "3 of 5 criteria counted" },
      { label: "Precision", value: "0.800" },
    ],
    reasons: (all) => {
      assert.equal(all[0].text, "The rubric's worst error was Severe. The two reviews called the response Moderate and Mild, and estimated that 40% and 30% of specialists would call it Severe. The final worst error is Moderate.");
      assert.match(all[1].text, /raised recall from 0\.600 to 1\.000/);
      assert.deepEqual(all.slice(2).map(r => r.criteria?.map(c => c.id)), [["C4"], ["C6"], ["C2", "C3", "C5"]]);
      assert.equal(all[3].text, "Left out of recall because the raters judged leaving it out harmless.");
      assert.equal(all[4].text, "All counted toward recall.");
    } },
  { label: "before the reviews, the rubric's own result shows as not final", score: pending, recallNote: "3 of 5 criteria counted",
    reasons: (all) => {
      assert.match(all[0].text, /two automated reviews have not finished/);
      assert.equal(all[0].command, "GRADE");
      assert.equal(scoreTiles(pending, CRITERIA)[1].note, "not final");
    } },
  { label: "a missing label leaves F1 blank and names the item", score: { ...luna, final: false, f1: null, recall: null, precision: null, missingStepLabels: ["Stop the drug."], caseId: "Syn001", rubric: "run1" } as TextV2Score, recallNote: undefined,
    reasons: (all) => assert.match(all.at(-1)!.text, /answer-tables\/Syn001\.run1\.grading\.json.* Items: "Stop the drug\."$/) },
  { label: "a criterion only some raters leave out says how many", score: { ...luna, recallLeftOutBy: { C6: { "no omission harm": 2 } } } as TextV2Score, recallNote: undefined,
    reasons: (all) => assert.equal(all[2].text, "2 of 3 raters left it out of recall because leaving it out is harmless. Recall uses the median over raters.") },
];

test("score tiles and recall reasons by left-out shape", () => eachCase(LEFT_OUT, (c) => c.label, (c) => {
  c.reasons(scoreReasons(c.score, CRITERIA, "GRADE"));
  const tiles = scoreTiles(c.score, CRITERIA);
  if (c.tiles) assert.deepEqual(tiles, c.tiles);
  assert.equal(tiles[2].note, c.recallNote);
}));

test("provenance names the raters and a judge outside the study setup", () => {
  assert.deepEqual(scoreProvenance(luna), [
    "Rated by Sol, Gemini and Opus; every item is rated and both reviews are in, so the score is final.",
    "Judged by GPT-6.1 Sol through OpenRouter at the provider's default effort.",
    "Reviewed twice by gpt-6.1-sol through OpenAI at high effort.",
  ]);
  assert.match(scoreProvenance(pending)[0], /two automated reviews are pending, so the score is not final/);
});
