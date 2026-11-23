import type { HealthResponse } from "./types";

export type GatewayState = "checking" | "online" | "offline";

/** Is the gateway running? The UI works in preview mode either way. */
export async function checkGateway(timeoutMs = 1200): Promise<GatewayState> {
  try {
    const res = await fetch("/api/health", { signal: AbortSignal.timeout(timeoutMs) });
    if (!res.ok) return "offline";
    const body = (await res.json()) as Partial<HealthResponse>;
    return body.status ? "online" : "offline";
  } catch {
    return "offline";
  }
}
