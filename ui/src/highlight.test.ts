import { describe, expect, it } from "vitest";
import { assignPlaceholders, cut } from "./highlight";
import { buildPreview, SAMPLE_GOLD, SAMPLE_LETTER } from "./preview";
import type { EntityType } from "./types";

const span = (start: number, end: number, type: EntityType, text: string) => ({ start, end, type, text });

describe("cut (code-point offsets)", () => {
  it("highlights correctly on a Devanagari letter with an emoji before the name", () => {
    const text = "नमस्ते 🙏 मेरा नाम सुनीता शर्मा है";
    const name = "सुनीता शर्मा";
    // Python-style code-point offsets, as the API sends them
    const cpStart = Array.from(text.slice(0, text.indexOf(name))).length;
    const cpEnd = cpStart + Array.from(name).length;
    const pieces = cut(text, [span(cpStart, cpEnd, "NAME", name)]);
    expect(pieces.find((p) => p.item)?.text).toBe(name);
    // text.slice with the same numbers would be off by one because of the emoji
    expect(text.slice(cpStart, cpEnd)).not.toBe(name);
    expect(pieces.map((p) => p.text).join("")).toBe(text);
  });

  it("keeps all text and skips overlaps", () => {
    const pieces = cut("abcdef", [
      { start: 1, end: 3 },
      { start: 2, end: 4 },
      { start: 4, end: 6 },
    ]);
    expect(pieces.map((p) => p.text)).toEqual(["a", "bc", "d", "ef"]);
  });

  it("matches the sample letter's gold offsets", () => {
    for (const g of SAMPLE_GOLD) {
      expect(Array.from(SAMPLE_LETTER).slice(g.start, g.end).join("")).toBe(g.text);
    }
  });
});

describe("assignPlaceholders", () => {
  it("numbers per label, reuses tokens for the same value, shares PHONE across countries", () => {
    const a = span(0, 12, "NAME", "Rajesh Kumar");
    const b = span(20, 26, "NAME", "Sunita");
    const c = span(40, 52, "NAME", "rajesh  kumar");
    const d = span(60, 70, "PHONE_IN", "9845012763");
    const e = span(80, 92, "PHONE_EU", "+49301234567");
    const f = span(100, 104, "ACCOUNT_NO", "4521");
    const t = assignPlaceholders([c, b, a, e, d, f]);
    expect(t.get(a)).toBe("[NAME_1]");
    expect(t.get(b)).toBe("[NAME_2]");
    expect(t.get(c)).toBe("[NAME_1]");
    expect(t.get(d)).toBe("[PHONE_1]");
    expect(t.get(e)).toBe("[PHONE_2]");
    expect(t.get(f)).toBe("[ACCT_1]");
  });
});

describe("buildPreview", () => {
  it("system C masks everything: nothing crosses, sent text matches the explain-back", () => {
    const v = buildPreview("C");
    expect(v.stats).toEqual({ inLetter: 7, found: 7, crossed: 0, restored: 4 });
    const sent = v.sent.map((p) => p.text).join("");
    expect(sent).toContain("I am [NAME_1], PAN [PAN_1], Aadhaar [AADHAAR_1].");
    expect(sent).toContain("account ending [ACCT_1]");
    expect(sent).toContain("Mera naam [NAME_1] hai, please meri patni [NAME_2] ji ko bhi [PHONE_1]");
    expect(v.restored.map((p) => p.text).join("")).toBe(
      "Dear Rajesh Kumar, we have raised a dispute for the Rs 45,000 debit on your account ending 4521. " +
        "We will call you and Sunita ji on +91 98450 12763 within two working days.",
    );
  });

  it("system A lets the names through, and the reply carries them in clear", () => {
    const v = buildPreview("A");
    expect(v.stats.crossed).toBe(2);
    const sentLeaks = v.sent.filter((p) => p.kind === "leak").map((p) => p.text);
    expect(sentLeaks).toEqual(["Rajesh Kumar", "Sunita"]);
    expect(v.reply.filter((p) => p.kind === "leak").map((p) => p.text)).toEqual(["Rajesh Kumar", "Sunita"]);
  });

  it("system D marks the escalated span", () => {
    const v = buildPreview("D");
    expect(v.original.filter((p) => p.escalated).map((p) => p.text)).toEqual(["Sunita"]);
  });

  it("every panel's key links back to a table row", () => {
    for (const sys of ["A", "B", "C", "D"] as const) {
      const v = buildPreview(sys);
      const keys = new Set(v.rows.map((r) => r.key));
      for (const p of [...v.original, ...v.sent, ...v.reply, ...v.restored]) {
        if (p.key) expect(keys.has(p.key)).toBe(true);
      }
    }
  });
});
