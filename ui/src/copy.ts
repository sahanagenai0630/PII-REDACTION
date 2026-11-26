import type { HoldReason } from "./types";

/** Plain-language reasons a letter is held (pipeline/hold.py). */
export const HOLD_TEXT: Record<HoldReason, string> = {
  uncertain_band: "The model was unsure about a detail.",
  leftover_scan: "Something that looks personal is still visible after redaction.",
  hinglish_low_confidence: "Hinglish letter with low confidence on names.",
  unvalidated_shape_no_cue: "A number shaped like an Aadhaar or card fails its checksum and has no cue word.",
};

export const HOLD_SHORT: Record<HoldReason, string> = {
  uncertain_band: "Uncertain detail",
  leftover_scan: "Leftover after redaction",
  hinglish_low_confidence: "Hinglish, low name confidence",
  unvalidated_shape_no_cue: "ID-shaped number, checksum fails",
};

export const LEFTOVER_TEXT: Record<string, string> = {
  pan_shape: "PAN-shaped text",
  aadhaar_shape_checksum_failed: "12 digits, Verhoeff fails",
  card_shape_checksum_failed: "Card-length digits, Luhn fails",
  long_digit_run: "8 or more digits in a row",
  email_or_upi_like: "Email- or UPI-like text",
  title_then_capitalised_word: "Title followed by a name",
};
