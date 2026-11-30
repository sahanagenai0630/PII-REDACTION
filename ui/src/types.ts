// Mirrors contracts/ (docs/contracts.md). Keep in step with the Python models.

export type EntityType =
  | "NAME" | "ADDRESS" | "DOB"
  | "PAN" | "AADHAAR" | "IFSC" | "PHONE_IN" | "UPI"
  | "IBAN" | "DE_TAXID" | "FR_NIR" | "ES_DNI" | "PHONE_EU"
  | "CARD" | "EMAIL" | "ACCOUNT_NO" | "POLICY_NO" | "CLAIM_NO"
  | "GSTIN" | "VOTER_ID" | "PASSPORT_IN" | "DL_IN" | "VAT_ID"
  | "ORG" | "LOCATION";

export type Source = "rule" | "model" | "llm" | "gold";
export type Lang = "en" | "hi" | "hi-Latn" | "de" | "fr" | "es";
export type SystemId = "A" | "B" | "C" | "D" | "BLLM";

/** Offsets are code points into the original text, end exclusive. */
export interface Span {
  start: number;
  end: number;
  type: EntityType;
  text: string;
  source: Source;
  score: number | null;
  lang: Lang;
  validated: boolean | null;
}

export type ComponentStatus = "ok" | "degraded" | "down";

export interface HealthResponse {
  status: ComponentStatus;
  detector: ComponentStatus;
  model: ComponentStatus;
  ollama: ComponentStatus;
  vault: ComponentStatus;
  proxy: ComponentStatus;
}

/** A detected span plus its placeholder (proposed 25 Nov, pending Suraj's agreement). */
export interface RedactedSpan extends Span {
  placeholder: string | null;
}

export type HoldReason = "uncertain_band" | "leftover_scan" | "hinglish_low_confidence" | "unvalidated_shape_no_cue";
export type Task = "summarise" | "classify_intent" | "draft_reply";

export interface RestoreResponse {
  restored_text: string;
  restored: string[];
  unrestored: string[];
  invented: string[];
  ambiguous: string[];
}

export interface RoundtripResponse {
  request_id: string;
  spans: RedactedSpan[];
  redacted_text: string;
  held: boolean;
  hold_reasons: HoldReason[];
  llm_reply: string;
  restored_text: string | null;
  restore: RestoreResponse | null;
}

export interface ApiError {
  error: { code: string; message: string };
}

// ---- product endpoints (api/product.py) ---------------------------------------------------

export interface DemoInfo {
  llm: { provider: string; label: string; where: string };
  model: { id: string; loaded: boolean; threshold: number };
  systems: { built: SystemId[]; planned: SystemId[] };
  caller: { name: string; role: "anonymous" | "redact" | "restore" };
  synthetic_only: boolean;
  review: { held: number; approved: number; rejected: number };
}

export interface Sample {
  id: string;
  title: string;
  lang: Lang;
  text: string;
}

export interface RedactResponse {
  request_id: string;
  redacted_text: string;
  spans: RedactedSpan[];
  held: boolean;
  hold_reasons: HoldReason[];
}

export interface HeldLetter {
  request_id: string;
  system: SystemId;
  lang: Lang;
  created_at: number;
  status: "held" | "approved" | "rejected";
  reasons: HoldReason[];
  leftovers: string[];
  text: string;
  redacted_text: string;
  spans: RedactedSpan[];
}

export interface ReviewOutcome {
  status: "approved" | "rejected" | "held";
  letter?: HeldLetter;
  llm_reply?: string;
  provider?: string | null;
  restored_text?: string;
  restore?: Omit<RestoreResponse, "restored_text">;
}

export interface AuditRow {
  request_id: string;
  reviewer: string;
  at: number;
  action: string;
  span_type: string | null;
}

export interface TypeResult {
  n: number;
  masked_recall: number;
  masked_ci: [number, number];
  typed_recall: number;
  strict_recall: number;
  char_recall: number;
  low_confidence: boolean;
  precision?: number | null;
}

export interface LangResult {
  n: number;
  masked_recall: number;
  name_recall: number | null;
  doc_leak_rate: number;
  docs: number;
}

export interface SystemResult {
  overall: {
    entities: number;
    masked_recall: number;
    masked_ci: [number, number];
    must_mask_recall: number;
    char_recall: number;
    precision: number;
    predicted_spans: number;
    doc_leak_rate: number;
    hard_case_masked_recall: number | null;
  };
  by_type: Record<string, TypeResult>;
  by_lang: Record<string, LangResult>;
  latency_ms_per_letter: number;
}

export interface ResultsSummary {
  split: string;
  letters: number;
  dataset_sha256: string;
  model: string;
  model_threshold: number;
  hardware: string;
  systems: Record<string, SystemResult>;
}

export interface PrivacyRow {
  system: string;
  letters: number;
  held: number;
  blocked: number;
  sent: number;
  sent_with_leak: number;
  values_outbound: number;
  partly_visible: number;
  by_type: Record<string, number>;
}

export interface CurveRow {
  setting: string;
  letters: number;
  held: number;
  leaked: number;
  leaked_and_held: number;
  held_share: number;
  leak_before: number;
  leak_after: number;
}

export interface RoundtripStudy {
  provider: string;
  intent_letters: number;
  intent_agree: number;
  reply_letters: number;
  details_in_baseline: number;
  details_kept: number;
  invented: number;
  letters_with_invented: number;
  real_values_in_raw_reply: number;
}

export interface SpeedRow {
  system: string;
  letters: number;
  p50_ms: number;
  p95_ms: number;
  letters_per_second: number;
}

export interface SpeedInfo {
  rows: SpeedRow[];
  hardware: string;
  peak_memory_mb: number | null;
  model_mb: number | null;
  llm_name: string | null;
  llm_mb: number | null;
}

export type RobustRow = { perturbation: string; letters: number; changed_details: number } & Record<string, number | string | null>;

export interface ResultsPayload {
  split: "dev";
  test: string;
  summary?: ResultsSummary;
  report?: unknown;
  privacy?: PrivacyRow[];
  review_curves?: Record<string, CurveRow[]>;
  roundtrip?: RoundtripStudy;
  speed?: SpeedInfo;
  robustness?: RobustRow[];
}
