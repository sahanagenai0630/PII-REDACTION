import type { ApiError, HealthResponse, RoundtripResponse, SystemId, Task } from "./types";

export type GatewayState = "checking" | "online" | "offline";

export interface Gateway {
  state: GatewayState;
  /** True while the gateway runs on its stub pipeline (detector not "ok"). */
  stub: boolean;
}

/** Is the gateway running? The UI works in preview mode either way. */
export async function checkGateway(timeoutMs = 1200): Promise<Gateway> {
  try {
    const res = await fetch("/api/health", { signal: AbortSignal.timeout(timeoutMs) });
    if (!res.ok) return { state: "offline", stub: false };
    const body = (await res.json()) as Partial<HealthResponse>;
    return body.status ? { state: "online", stub: body.detector !== "ok" } : { state: "offline", stub: false };
  } catch {
    return { state: "offline", stub: false };
  }
}

/**
 * Run one letter through redact, LLM and restore. The Vite dev server adds the
 * X-API-Key header (DEMO_RESTORE_KEY), so the key never reaches the browser.
 */
export async function roundtrip(text: string, system: SystemId, task: Task): Promise<RoundtripResponse> {
  const res = await fetch("/api/roundtrip", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, system, task }),
    signal: AbortSignal.timeout(30_000),
  });
  const body = (await res.json()) as RoundtripResponse | ApiError;
  if (!res.ok || "error" in body) {
    const err = "error" in body ? body.error : { code: "http_error", message: `status ${res.status}` };
    throw new Error(`${err.code}: ${err.message}`);
  }
  return body;
}
