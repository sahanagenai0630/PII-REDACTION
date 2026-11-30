import type { HoldReason } from "./types";

/** Plain-language reasons a letter is held (pipeline/hold.py). */
export const HOLD_TEXT: Record<HoldReason, string> = {
  uncertain_band: "The detector was unsure about one of the details.",
  leftover_scan: "Something that looks personal is still visible after masking.",
  hinglish_low_confidence: "A name in a Hinglish letter was found with low confidence.",
  unvalidated_shape_no_cue: "A number looks like an Aadhaar or card number but is not a valid one, and nothing around it says what it is.",
};

export const HOLD_SHORT: Record<HoldReason, string> = {
  uncertain_band: "Detector unsure",
  leftover_scan: "Possible personal data left",
  hinglish_low_confidence: "Unsure Hinglish name",
  unvalidated_shape_no_cue: "Unclear ID-like number",
};

export const LEFTOVER_TEXT: Record<string, string> = {
  pan_shape: "Looks like a PAN",
  aadhaar_shape_checksum_failed: "12-digit number, not a valid Aadhaar",
  card_shape_checksum_failed: "Card-length number, not a valid card",
  long_digit_run: "Long number (8+ digits)",
  email_or_upi_like: "Looks like an email or UPI ID",
  title_then_capitalised_word: "Title followed by a name",
};
