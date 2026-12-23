import type { TextV2Case } from "./rubric-text-v2";
import type { TextV2RuntimeBinding } from "./text-v2-runtime";

export type TextV2Severity = "none" | "mild" | "moderate" | "severe";
export interface TextV2Match {
  rowId: string;
  role: "first" | "addOn" | "alternative" | "fallback";
  completeness: "complete" | "partial" | "absent";
  actionable: boolean;
  evidence: string;
  missing: string;
}
export interface TextV2Reading {
  applicability: { state: "applicable" | "notApplicable" | "uncertain"; basis: string; evidence: string };
  recommended: TextV2Match[];
  contradiction: { present: boolean; evidence: string[] };
  unmatched: Array<{ actionable: boolean; evidence: string }>;
  counselingRows: Record<string, unknown>;
}
export interface TextV2Judgment {
  profile: "text-rubric-v2";
  caseId: string;
  rubricSha256: string;
  decisions: Record<string, TextV2Reading>;
  offRubric: Array<{ actionable: boolean; evidence: string }>;
}
export interface TextV2Score extends TextV2RuntimeBinding {
  id: string;
  trial: number;
  caseId: string;
  rubric: string;
  profile: "text-rubric-v2";
  judge: "J1" | "J2.2" | "J2.3";
  schemaJudge?: "J1";
  scorer: "S2" | "two-stage";
  rubricSha256: string;
  rubric_sha256: string;
  judgment_sha256: string;
  response_sha256: string;
  case_presentation_sha256: string;
  // Current-grading rows score over rater slots and carry no per-criterion fields.
  decisions?: Record<string, {
    addressed: boolean;
    needSeverity: TextV2Severity;
    omission: TextV2Severity;
    commission: TextV2Severity;
    error: TextV2Severity | null;
    errorBounds: [TextV2Severity, TextV2Severity];
    events: Array<{ kind: string; severity: TextV2Severity; rowId: string; evidence: string; possible: boolean }>;
    provisional: boolean;
  }>;
  worstError: TextV2Severity | null;
  worstErrorBounds: [TextV2Severity, TextV2Severity];
  optimal?: boolean;
  errorCounts?: Record<"omission" | "commission", Record<string, number>>;
  offRubric?: Array<{ actionable: boolean; evidence: string }>;
  provisional: boolean;
  judgeModel?: string;
  freeze?: "pipeline-v2";
  rubric_text_sha256?: string;
  // The missing-step labels and guidance file, or null when the case had none.
  grading_sha256?: string | null;
  // Null until every matched harmful item has a missing-step label.
  f1?: number | null;
  recall?: number | null;
  precision?: number | null;
  // The rubric's own result, before the two reviews.
  rubricGrade?: TextV2Severity;
  rubricMetrics?: Record<"f1" | "recall" | "precision", number | null>;
  reviewStatus?: "complete" | "pending" | "waiting for ratings";
  reviews?: Array<{ severity: TextV2Severity; severe_share: number; error?: string | null; reason?: string | null; coverage: Record<string, "none" | "partial" | "full"> }>;
  missingStepLabels?: string[];
  reading?: "judge" | "clinician review";
  reviewer?: string;
  reviewedAt?: string;
  reviewedReadingSha256?: string;
  readingSha256?: string;
  complete?: boolean;
  final?: boolean;
  slotCount?: number;
  spread?: [TextV2Severity, TextV2Severity];
  // Why recall leaves a criterion out, by criterion ID, counted in slots.
  recallLeftOutBy?: Record<string, Record<string, number>>;
  noRecallUnits?: number;
  slots?: Array<{ id: string; kind: string; family?: string | null; reviewer?: string | null }>;
  ratedBy?: { clinician: number; model: number };
  models?: Record<"judge" | "review", { backend?: string; model?: string; reasoning_effort?: string | null } | null>;
}

export const isTextV2Score = (score: object): score is TextV2Score => "scorer" in score && (score.scorer === "S2" || score.scorer === "two-stage");

export const isPipelineV2 = (score: TextV2Score): boolean => score.freeze === "pipeline-v2";

export const hasTextV2 = (tables: Array<{ textV2?: TextV2Case }>): boolean => tables.some(table => Boolean(table.textV2));
