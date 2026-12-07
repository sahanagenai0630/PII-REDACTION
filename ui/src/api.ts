import type {
  EntityType,
  V2Analysis,
  V2Document,
  V2Info,
  V2Job,
  V2Held,
  V2Terms,
  V2Task,
  V2Sample,
  ApiError,
  AuditRow,
  DemoInfo,
  HealthResponse,
  HeldLetter,
  RedactResponse,
  ResultsPayload,
  ReviewOutcome,
  RoundtripResponse,
  Sample,
  SystemId,
  Task,
} from "./types";

/**
 * In development Vite forwards /api/* to the gateway on :8000. In the built product the gateway
 * serves this page itself, so calls go to the same origin with no prefix.
 */
const BASE = import.meta.env.DEV ? "/api" : "";

/**
 * The demo signs in as the case officer (restore role) with a key from /demo/session (DEMO_MODE,
 * localhost only), held in memory. The permission rule itself stays on the server: without the
 * restore role, /restore answers 403 and the round trip returns no real values.
 */
let officerKey: string | undefined;

export class GatewayError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
  }
}

async function call<T>(path: string, init: RequestInit = {}, timeoutMs = 15_000, retried = false): Promise<T> {
  const headers = new Headers(init.headers);
  if (typeof init.body === "string") headers.set("Content-Type", "application/json"); // FormData sets its own
  if (officerKey) headers.set("X-API-Key", officerKey);
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, { ...init, headers, signal: AbortSignal.timeout(timeoutMs) });
  } catch (e) {
    const timedOut = e instanceof DOMException && e.name === "TimeoutError";
    throw new GatewayError(0, timedOut ? "timeout" : "offline", timedOut ? "the gateway took too long" : "the gateway is not reachable");
  }
  const body = (await res.json().catch(() => ({}))) as T | ApiError;
  // The demo key is made fresh each time the gateway starts. If it restarted while this page was open,
  // fetch the new key once and repeat the request, so the page keeps the case officer's role.
  if (res.status === 401 && officerKey && !retried && path !== "/demo/session") {
    officerKey = undefined;
    if (await startSession()) return call<T>(path, init, timeoutMs, true);
  }
  if (!res.ok || (body && typeof body === "object" && "error" in body)) {
    const err = (body as ApiError).error ?? { code: "http_error", message: `status ${res.status}` };
    throw new GatewayError(res.status, err.code, err.message);
  }
  return body as T;
}

/** Sign in as the case officer. A busy gateway (the model loading, an AI answer running) gets three tries. */
export async function startSession(): Promise<boolean> {
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      const s = await call<{ officer: string; viewer: string }>("/demo/session", {}, 8000);
      officerKey = s.officer || undefined;
      return Boolean(officerKey);
    } catch (e) {
      if (e instanceof GatewayError && e.status === 404) return false; // not a local demo: no demo keys here
      await new Promise((r) => setTimeout(r, 1500));
    }
  }
  return false;
}

export function hasSession(): boolean {
  return Boolean(officerKey);
}

export const api = {
  health: () => call<HealthResponse>("/health", {}, 4000),
  info: () => call<DemoInfo>("/demo/info", {}, 20_000),
  samples: () => call<Sample[]>("/demo/samples"),
  results: () => call<ResultsPayload>("/demo/results"),
  redact: (text: string, system: SystemId) =>
    call<RedactResponse>("/redact", { method: "POST", body: JSON.stringify({ text, system }) }, 60_000),
  /** The local LLM on a laptop CPU can take a minute or more. */
  roundtrip: (text: string, system: SystemId, task: Task) =>
    call<RoundtripResponse>("/roundtrip", { method: "POST", body: JSON.stringify({ text, system, task }) }, 300_000),
  queue: () => call<HeldLetter[]>("/review/queue"),
  audit: () => call<AuditRow[]>("/review/audit"),
  review: (requestId: string, body: Record<string, unknown>) =>
    call<ReviewOutcome>(`/review/${requestId}`, { method: "POST", body: JSON.stringify(body) }, 300_000),
};

/* ---------------------------------------------------------------- MVP (/v2) */
const json = (body: unknown) => ({ method: "POST", body: JSON.stringify(body) });
const AI_WAIT = 600_000; // a local AI on a laptop CPU can take minutes on a long document

export const v2 = {
  info: () => call<V2Info>("/v2/info", {}, 20_000),
  samples: () => call<V2Sample[]>("/v2/samples"),
  analyse: (text: string, task: V2Task, question?: string, system: "C" | "D" = "C") =>
    call<V2Analysis>("/v2/analyse", json({ text, task, question: question || undefined, system }), AI_WAIT),
  held: () => call<V2Held[]>("/v2/held"),
  /** Release (after optional edits by the reviewer) or reject a held item. */
  release: (id: string, approve: boolean, edits?: { hide: { start: number; end: number; type: EntityType }[]; show: { start: number; end: number }[] }) =>
    call<V2Analysis>(`/v2/held/${id}`, json({ approve, ...(edits ?? {}) }), AI_WAIT),
  extensionUrl: `${BASE}/v2/extension.zip`,
  upload: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return call<V2Document>("/v2/documents", { method: "POST", body: fd }, AI_WAIT);
  },
  /** Ask more about something already protected and answered: same placeholders, earlier turns included. */
  followUp: (id: string, question: string) => call<V2Analysis>(`/v2/followup/${id}`, json({ question }), AI_WAIT),
  askDoc: (id: string, task: V2Task, question?: string) =>
    call<V2Analysis>(`/v2/documents/${id}/ask`, json({ task, question: question || undefined }), AI_WAIT),
  batch: (file: File, mode: "fast" | "ai") => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("mode", mode);
    return call<V2Job>("/v2/batch", { method: "POST", body: fd }, 120_000);
  },
  job: (id: string) => call<V2Job>(`/v2/batch/${id}`),
  cancel: (id: string) => call<unknown>(`/v2/batch/${id}/cancel`, { method: "POST" }),
  terms: () => call<V2Terms>("/v2/terms"),
  saveCategory: (c: { name: string; description?: string; terms: string[]; patterns: string[]; enabled: boolean }) =>
    call<V2Terms>("/v2/terms/category", json(c)),
  deleteCategory: (name: string) => call<V2Terms>(`/v2/terms/${encodeURIComponent(name)}`, { method: "DELETE" }),
  uploadTerms: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return call<V2Terms & { added: number }>("/v2/terms/upload", { method: "POST", body: fd });
  },
  testTerms: (text: string) =>
    call<{ hits: Record<string, number>; spans?: { start: number; end: number; category: string }[] }>("/v2/terms/test", json({ text })),
  evals: () => call<Record<string, unknown>>("/v2/evals"),
};

/** Downloads go through fetch so the access key is sent; the browser then saves the file. */
export async function download(path: string, filename: string): Promise<void> {
  const headers = new Headers();
  if (officerKey) headers.set("X-API-Key", officerKey);
  const res = await fetch(`${BASE}${path}`, { headers });
  if (!res.ok) throw new GatewayError(res.status, "download_failed", "the file could not be downloaded");
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 2000);
}
