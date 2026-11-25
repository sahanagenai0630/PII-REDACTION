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
