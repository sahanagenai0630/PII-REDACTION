import { describe, expect, it } from "vitest";
import { assignPlaceholders, cut } from "./highlight";
import { markValues, splitPlaceholders } from "./text";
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

describe("splitPlaceholders", () => {
  it("finds canonical tokens, including multi-part labels, and keeps all text", () => {
    const text = "Dear [NAME_1], your [PASSPORT_IN_1] and [ACCT_12] are noted. [name_1] is not canonical.";
    const pieces = splitPlaceholders(text);
    expect(pieces.filter((p) => p.token).map((p) => p.token)).toEqual(["[NAME_1]", "[PASSPORT_IN_1]", "[ACCT_12]"]);
    expect(pieces.map((p) => p.text).join("")).toBe(text);
  });
});

describe("markValues", () => {
  it("marks each restored value, longest first, without overlaps, in code points", () => {
    const text = "🙏 Dear Rajesh Kumar, we call Rajesh on +91 98450 12763.";
    const values = new Map([
      ["[NAME_1]", "Rajesh Kumar"],
      ["[NAME_2]", "Rajesh"],
      ["[PHONE_1]", "+91 98450 12763"],
    ]);
    const pieces = markValues(text, values);
    expect(pieces.filter((p) => p.item).map((p) => [p.text, p.item?.token])).toEqual([
      ["Rajesh Kumar", "[NAME_1]"],
      ["Rajesh", "[NAME_2]"],
      ["+91 98450 12763", "[PHONE_1]"],
    ]);
    expect(pieces.map((p) => p.text).join("")).toBe(text);
  });
});
