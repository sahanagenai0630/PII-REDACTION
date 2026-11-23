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
