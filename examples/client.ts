/**
 * A small TypeScript client for the Privacy Gateway service: redact, guard, restore, forget.
 *
 * UNTESTED. This file was written against docs/component/http-api.md. It passes the TypeScript
 * compiler's strict type check, but it has never been run against a service. Treat it as a
 * starting point and test it in your own project.
 *
 * It uses only `fetch` (Node 18 or later, Deno, Bun, browsers). Call the gateway from your server,
 * not from a browser: the caller key must not reach end users, and /v1/restore returns real values.
 *
 *   const pg = new PrivacyGatewayClient("http://127.0.0.1:8200", process.env.PG_API_KEY!);
 *   const masked = await pg.redact("Refund to IBAN DE89 3704 0044 0532 0130 00.");
 *   if (masked.held) throw new Error("held for review: " + masked.hold_reasons.join(", "));
 *   await pg.guard(masked.text);                       // throws if an ID is still visible
 *   const reply = await myLlm(masked.text);            // your own LLM call
 *   const restored = await pg.restore(masked.request_id, reply);
 *   await pg.forget(masked.request_id);
 *
 * For chat, you do not need this client: point an OpenAI-compatible SDK at `${baseUrl}/v1`.
 */

export interface RedactedSpan {
  start: number;
  end: number;
  type: string;
  placeholder: string;
  source: string;
}

export interface Redacted {
  /** The masked text. */
  text: string;
  /** Key of the placeholder map; needed to restore or forget. */
  request_id: string;
  /** True when the gateway is not sure the text is clean. Do not send it unreviewed. */
  held: boolean;
  /** Reason names, never values. */
  hold_reasons: string[];
  leftovers: string[];
  lang: string;
  /** Offsets into the text you sent, never the values. */
  spans: RedactedSpan[];
}

export interface Restored {
  /** The text with real values put back. Handle it as personal data. */
  text: string;
  restored: string[];
  unrestored: string[];
  /** Placeholder-shaped text that is not in the map. Left as written. */
  invented: string[];
  ambiguous: string[];
  leftover: string[];
  /** True when invented, ambiguous and leftover are all empty. */
  complete: boolean;
}

/** An error answer from the gateway. `code` is stable; `message` never repeats your text. */
export class PrivacyGatewayError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    /** Extra fields of the error, such as `types`, `reasons`, `leftovers` or `limit`. */
    readonly details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "PrivacyGatewayError";
  }

  /** The text must not be sent: it was held, or an ID is still visible. Do not retry the same text. */
  get mustNotSend(): boolean {
    return this.status === 422;
  }
}

export class PrivacyGatewayClient {
  private readonly baseUrl: string;

  constructor(
    baseUrl: string,
    private readonly apiKey: string,
    private readonly timeoutMs = 30_000,
  ) {
    this.baseUrl = baseUrl.replace(/\/+$/, "");
  }

  /** Mask one text. `lang` is en, hi, hi-Latn, de, fr or es; guessed when left out. */
  redact(text: string, lang?: string): Promise<Redacted> {
    return this.post<Redacted>("/v1/redact", lang ? { text, lang } : { text });
  }

  /** Last check before text leaves. Resolves when it may go; throws code "egress_blocked" otherwise. */
  async guard(text: string): Promise<void> {
    await this.post<unknown>("/v1/guard", { text });
  }

  /** Put the real values back into text that carries this request's placeholders. */
  restore(requestId: string, text: string): Promise<Restored> {
    return this.post<Restored>("/v1/restore", { request_id: requestId, text });
  }

  /** Delete this request's placeholder map now. */
  async forget(requestId: string): Promise<void> {
    await this.post<unknown>("/v1/forget", { request_id: requestId });
  }

  /** True when the service answers /health with 200. Needs no key. */
  async healthy(): Promise<boolean> {
    try {
      const res = await fetch(`${this.baseUrl}/health`, { signal: AbortSignal.timeout(this.timeoutMs) });
      return res.status === 200;
    } catch {
      return false;
    }
  }

  private async post<T>(path: string, body: unknown): Promise<T> {
    const res = await fetch(`${this.baseUrl}${path}`, {
      method: "POST",
      headers: { Authorization: `Bearer ${this.apiKey}`, "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(this.timeoutMs),
    });
    // The response is read as JSON either way. Nothing from the request is put into an error.
    let data: unknown;
    try {
      data = await res.json();
    } catch {
      throw new PrivacyGatewayError(res.status, "bad_response", "the gateway did not answer with JSON");
    }
    if (!res.ok) {
      const error = (data as { error?: Record<string, unknown> })?.error ?? {};
      const { message, code, type: _type, ...details } = error;
      throw new PrivacyGatewayError(
        res.status,
        typeof code === "string" ? code : "http_error",
        typeof message === "string" ? message : `the gateway answered ${res.status}`,
        details,
      );
    }
    return data as T;
  }
}
