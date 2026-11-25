import { describe, expect, it } from "vitest";
import { buildLive } from "./live";
import { SAMPLE_GOLD, SAMPLE_LETTER } from "./preview";
import type { RedactedSpan, RoundtripResponse } from "./types";

// What the gateway's stub pipeline returns for the sample letter (all values synthetic).
const span = (start: number, end: number, type: RedactedSpan["type"], placeholder: string): RedactedSpan => ({
  start,
  end,
  type,
  text: Array.from(SAMPLE_LETTER).slice(start, end).join(""),
  source: "rule",
  score: 0.99,
  lang: "en",
  validated: true,
  placeholder,
});

const SPANS = [span(33, 43, "PAN", "[PAN_1]"), span(211, 226, "PHONE_IN", "[PHONE_1]")];
const REDACTED = SAMPLE_LETTER.replace("AKRPK4821M", "[PAN_1]").replace("+91 98450 12763", "[PHONE_1]");
const REPLY = "Dear Customer, we have noted [PAN_1], [PHONE_1] and [NAME_7]. (stub reply)";

const response = (withRestore: boolean): RoundtripResponse => ({
  request_id: "00000000-0000-4000-8000-000000000001",
  spans: SPANS,
  redacted_text: REDACTED,
  held: false,
  hold_reasons: [],
  llm_reply: REPLY,
  restored_text: withRestore ? REPLY.replace("[PAN_1]", "AKRPK4821M").replace("[PHONE_1]", "+91 98450 12763") : null,
  restore: withRestore
    ? { restored_text: "", restored: ["[PAN_1]", "[PHONE_1]"], unrestored: [], invented: ["[NAME_7]"], ambiguous: [] }
    : null,
});

describe("buildLive", () => {
  it("draws the redacted text exactly as the gateway sent it", () => {
    const v = buildLive(SAMPLE_LETTER, SAMPLE_GOLD, response(true), true);
    expect(v.sent.map((p) => p.text).join("")).toBe(REDACTED);
    expect(v.original.map((p) => p.text).join("")).toBe(SAMPLE_LETTER);
  });

  it("marks every gold detail the response did not mask as a leak", () => {
    const v = buildLive(SAMPLE_LETTER, SAMPLE_GOLD, response(true), true);
    expect(v.stats).toEqual({ inLetter: 7, found: 2, crossed: 5, restored: 2 });
    const leaked = v.sent.filter((p) => p.kind === "leak").map((p) => p.text);
    expect(leaked).toContain("Rajesh Kumar");
    expect(leaked).toContain("7394 2618 0533");
  });

  it("uses the response's placeholders and keeps invented ones unrestored", () => {
    const v = buildLive(SAMPLE_LETTER, SAMPLE_GOLD, response(true), true);
    expect(v.rows.find((r) => r.gold.type === "PAN")?.token).toBe("[PAN_1]");
    expect(v.restored.map((p) => p.text).join("")).toBe(response(true).restored_text);
    expect(v.restored.some((p) => p.text === "[NAME_7]" && p.kind === "plain")).toBe(true);
  });

  it("shows no real values in the restored panel without the restore role", () => {
    const v = buildLive(SAMPLE_LETTER, SAMPLE_GOLD, response(false), true);
    const text = v.restored.map((p) => p.text).join("");
    expect(text).not.toContain("AKRPK4821M");
    expect(text).toMatch(/restore role/);
  });

  it("lists masked spans the gold labels do not have", () => {
    const extra = { ...response(true), spans: [...SPANS, span(0, 4, "NAME", "[NAME_1]")] };
    extra.redacted_text = "[NAME_1]" + REDACTED.slice(4);
    const v = buildLive(SAMPLE_LETTER, SAMPLE_GOLD, extra, true);
    expect(v.rows.some((r) => r.gold.id.startsWith("extra-") && r.token === "[NAME_1]")).toBe(true);
  });
});
