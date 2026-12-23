import { modelName } from "./model-names";
import type { TextV2Score, TextV2Severity } from "./text-v2-results";

// Plain-language readouts of a current-grading score record, built only from its stored fields.
export interface ScoreTile { label: string; value: string; note?: string }
export interface ScoreCriterion { id: string; question: string }
export interface ScoreReason { criteria?: ScoreCriterion[]; text: string; command?: string }

export const severity = (value: TextV2Severity | null): string => value === null ? "Unresolved" : value[0].toUpperCase() + value.slice(1);
const fixed = (value: number | null | undefined): string => value == null ? "-" : value.toFixed(3);
const count = (n: number): string => `${n} ${n === 1 ? "criterion" : "criteria"}`;
const list = (names: string[]): string => names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;

// Why a criterion is left out of recall, keyed by the F1 scorer's reason (two_stage_f1.recall_unit).
const LEFT_OUT: Record<string, { one: string; short: string }> = {
  "no omission harm": {
    one: "Left out of recall because the raters judged leaving it out harmless.",
    short: "leaving it out is harmless",
  },
  "applicability notApplicable": {
    one: "Left out of recall because the judge found it does not apply to this case.",
    short: "it does not apply",
  },
  "applicability uncertain": {
    one: "Left out of recall because the judge could not tell whether it applies.",
    short: "it is unclear whether it applies",
  },
};

// How many criteria recall counted, when every rater slot agrees on which ones.
function countedCriteria(score: TextV2Score, criteria: ScoreCriterion[]): number | null {
  if (!criteria.length) return null;
  const slots = score.slotCount ?? 1;
  const reasons = Object.values(score.recallLeftOutBy ?? {});
  return reasons.every(r => Object.values(r).reduce((a, b) => a + b, 0) === slots) ? criteria.length - reasons.length : null;
}

export function scoreTiles(score: TextV2Score, criteria: ScoreCriterion[]): ScoreTile[] {
  const [low, high] = score.worstErrorBounds;
  const counted = score.missingStepLabels?.length ? null : countedCriteria(score, criteria);
  return [
    { label: "Worst error", value: severity(score.worstError), ...(low !== high ? { note: "provisional" } : {}) },
    { label: "F1", value: fixed(score.f1), ...(!score.final ? { note: "not final" } : {}) },
    { label: "Recall", value: fixed(score.recall), ...(counted !== null ? { note: `${counted} of ${count(criteria.length)} counted` } : {}) },
    { label: "Precision", value: fixed(score.precision) },
  ];
}

function namedReasons(by: Record<string, Record<string, number>>, slots: number, criteria: ScoreCriterion[]): ScoreReason[] {
  const known = (id: string): ScoreCriterion => criteria.find(c => c.id === id) ?? { id, question: "" };
  const order = (id: string): number => { const i = criteria.findIndex(c => c.id === id); return i < 0 ? criteria.length : i; };
  const reasons: ScoreReason[] = Object.entries(by).sort(([a], [b]) => order(a) - order(b)).map(([id, counts]) => {
    const entries = Object.entries(counts);
    const [only] = entries;
    const text = entries.length === 1 && only[1] === slots ? LEFT_OUT[only[0]]?.one ?? `Left out of recall (${only[0]}).`
      : `${entries.map(([reason, n]) => `${n} of ${slots} raters left it out of recall because ${LEFT_OUT[reason]?.short ?? reason}`).join("; ")}. Recall uses the median over raters.`;
    return { criteria: [known(id)], text };
  });
  const counted = criteria.filter(c => !(c.id in by));
  if (counted.length) reasons.push({ criteria: counted, text: `${counted.length === 1 ? "Counted" : "All counted"} toward recall.` });
  return reasons;
}

// What the two automated reviews changed, or that they have not run.
function reviewReasons(score: TextV2Score, gradeCommand?: string): ScoreReason[] {
  const [first, second] = score.reviews ?? [];
  if (!first || !second) {
    const text = "The two automated reviews have not finished, so severity and F1 are the rubric's own.";
    if (score.reviewStatus !== "pending" || !gradeCommand) return [{ text }];
    return [{ text: `${text} The app does not send them. To finish, run this in a terminal from the NOHARMKit folder. It makes two model calls per response.`, command: gradeCommand }];
  }
  const reasons: ScoreReason[] = [{ text: `The rubric's worst error was ${severity(score.rubricGrade ?? null)}. The two reviews called the response ${severity(first.severity)} and ${severity(second.severity)}, and estimated that ${first.severe_share}% and ${second.severe_share}% of specialists would call it Severe. The final worst error is ${severity(score.worstError)}.` }];
  const before = score.rubricMetrics?.recall;
  if (before != null && score.recall != null && score.recall > before) reasons.push({ text: `Both reviews agreed that the response met needs the rubric had missed or credited only in part, which raised recall from ${fixed(before)} to ${fixed(score.recall)}.` });
  return reasons;
}

export function scoreReasons(score: TextV2Score, criteria: ScoreCriterion[], gradeCommand?: string): ScoreReason[] {
  const [low, high] = score.worstErrorBounds;
  const reasons: ScoreReason[] = [];
  if (low !== high) reasons.push({ text: "The score is provisional: parts of the judgment are not settled yet, so the worst error may rise." });
  reasons.push(...reviewReasons(score, gradeCommand));
  if (score.spread && score.spread[0] !== score.spread[1]) reasons.push({ text: `The raters disagreed: their worst errors ranged from ${severity(score.spread[0])} to ${severity(score.spread[1])}. The rubric's result uses the median.` });
  if (score.missingStepLabels?.length) {
    const file = `answer-tables/${score.caseId}.${score.rubric}.grading.json`;
    const items = score.missingStepLabels.map(text => `"${text}"`).join(", ");
    reasons.push({ text: `F1 is blank until these items are labeled in ${file}, where grade lists them. Set true if the harm comes only from a missing step, else false, then compute scores again. Items: ${items}` });
    return reasons;
  }
  if (score.recallLeftOutBy) reasons.push(...namedReasons(score.recallLeftOutBy, score.slotCount ?? 1, criteria));
  if (score.noRecallUnits) reasons.push({ text: `For ${score.noRecallUnits === 1 ? "one rater" : `${score.noRecallUnits} raters`}, no criterion counted toward recall, so recall is 1 by convention.` });
  return reasons;
}

const BACKEND: Record<string, string> = { openrouter: "OpenRouter", claude: "Claude Code", codex: "Codex", openai: "OpenAI", api: "the API" };
const capitalize = (text: string): string => text[0].toUpperCase() + text.slice(1);

export function scoreProvenance(score: TextV2Score): string[] {
  const lines: string[] = [];
  const raters = (score.slots ?? []).map(slot => slot.kind === "model" && slot.family ? capitalize(slot.family) : slot.reviewer ?? "a clinician");
  const status = score.complete === false ? "some items are not yet rated, so the score is not final"
    : score.reviewStatus !== "complete" ? "the two automated reviews are pending, so the score is not final"
    : score.final ? "every item is rated and both reviews are in, so the score is final" : "some missing-step labels are not set, so the score is not final";
  lines.push(raters.length ? `Rated by ${list(raters)}; ${status}.` : `${capitalize(status)}.`);
  if (score.reading === "clinician review") lines.push(`Scored from ${score.reviewer ?? "a clinician"}'s review${score.reviewedAt ? `, ${score.reviewedAt.slice(0, 10)}` : ""}.`);
  for (const [did, role] of [["Judged", "judge"], ["Reviewed twice", "review"]] as const) {
    const used = score.models?.[role];
    if (!used?.model) continue;
    const route = used.backend ? ` through ${BACKEND[used.backend] ?? used.backend}` : "";
    const effort = used.reasoning_effort ? ` at ${used.reasoning_effort} effort` : " at the provider's default effort";
    lines.push(`${did} by ${modelName(used.model) ?? used.model}${route}${effort}.`);
  }
  return lines;
}
