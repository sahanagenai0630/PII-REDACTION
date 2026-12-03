import type {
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

async function call<T>(path: string, init: RequestInit = {}, timeoutMs = 15_000): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body) headers.set("Content-Type", "application/json");
  if (officerKey) headers.set("X-API-Key", officerKey);
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, { ...init, headers, signal: AbortSignal.timeout(timeoutMs) });
  } catch (e) {
    const timedOut = e instanceof DOMException && e.name === "TimeoutError";
    throw new GatewayError(0, timedOut ? "timeout" : "offline", timedOut ? "the gateway took too long" : "the gateway is not reachable");
  }
  const body = (await res.json().catch(() => ({}))) as T | ApiError;
  if (!res.ok || (body && typeof body === "object" && "error" in body)) {
    const err = (body as ApiError).error ?? { code: "http_error", message: `status ${res.status}` };
    throw new GatewayError(res.status, err.code, err.message);
  }
  return body as T;
}

export async function startSession(): Promise<boolean> {
  try {
    const s = await call<{ officer: string; viewer: string }>("/demo/session", {}, 3000);
    officerKey = s.officer || undefined;
    return Boolean(officerKey);
  } catch {
    return false;
  }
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
