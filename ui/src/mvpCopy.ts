/** Plain words for the MVP screens. One place, so the wording stays short and free of jargon. */
import type { V2Task } from "./types";

export const TASKS: { id: V2Task; label: string; hint: string }[] = [
  { id: "sentiment", label: "How does the customer feel?", hint: "Mood, urgency and topics, each backed by a quote" },
  { id: "ask", label: "Answer a question", hint: "Ask anything about the text" },
  { id: "draft_email", label: "Draft a reply", hint: "A polite reply addressed to the writer" },
  { id: "summarise", label: "Summarise", hint: "Up to five short points" },
  { id: "classify_intent", label: "What does the customer want?", hint: "Complaint, refund, claim, update…" },
  { id: "redact_only", label: "Only hide personal details", hint: "Nothing is sent to any AI" },
];

export const SIGNAL_TEXT: Record<string, string> = {
  refund_request: "Wants a refund",
  churn_risk: "May leave",
  escalation_threat: "May escalate",
  legal_threat: "Mentions legal action",
  repeat_issue: "Happened before",
  fraud_concern: "Possible fraud",
  staff_complaint: "Complaint about staff",
  praise: "Praise",
};

export const ASPECT_TEXT: Record<string, string> = {
  staff: "Staff",
  product: "Product",
  price: "Price",
  delivery: "Delivery",
  service: "Service",
  billing: "Billing",
  app_or_website: "App or website",
  branch_or_store: "Branch or store",
  other: "Other",
};

export const MOOD_TEXT: Record<string, string> = {
  positive: "Positive",
  neutral: "Neutral",
  negative: "Negative",
  mixed: "Mixed",
  unknown: "Not sure",
};

/** Why a request waits for a person (pipeline/hold.py reasons), in plain words. */
export const HELD_TEXT: Record<string, string> = {
  uncertain_band: "We were not sure about one detail.",
  leftover_scan: "Something that looks personal is still visible.",
  hinglish_low_confidence: "A name was found with low certainty.",
  unvalidated_shape_no_cue: "A long number looks like an ID, but we can't tell what it is.",
};

export const plain = (s: string) => s.replace(/_/g, " ");
