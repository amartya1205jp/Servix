// Typed API client. Relative paths only: Vite proxies them locally, Vercel rewrites them in production.
// Every cockpit call carries the anonymous workspace id so visitors never see each other's conversations.
import { workspaceId } from "./prefs";
import type {
  ApiErrorBody, Handover, MetricsResponse, ReadSampleResponse, SalesOpportunity, SalesStatus, SampleInfo, ThreadSummary,
  ThreadView, TicketRecord,
} from "./types";

export class ApiError extends Error {
  status: number;
  code: string;
  retryAfter?: number;
  constructor(status: number, body: ApiErrorBody | null) {
    super(body?.message || friendly(status));
    this.status = status;
    this.code = body?.error || "error";
    this.retryAfter = body?.retry_after_s;
  }
}

function friendly(status: number): string {
  if (status === 429) return "Servix is pacing requests to protect the free AI quota. Please wait a moment.";
  if (status === 503) return "Servix is busy right now. Please try again shortly.";
  if (status === 404) return "Not found.";
  if (status === 502 || status === 504) return "Can't reach the Servix server right now. Please try again in a moment.";
  if (status >= 500) return "Something went wrong on the server. Please try again.";
  return "The request could not be completed.";
}

// Reads give up after 20 s so a stalled server ends in a clear error, never an endless loader.
// Writes (reading a conversation can take up to ~90 s) keep the server's own deadline.
const READ_TIMEOUT_MS = 20_000;

async function call<T>(path: string, init?: RequestInit, accept202 = false): Promise<T> {
  let res: Response;
  const isRead = !init?.method || init.method === "GET";
  try {
    res = await fetch(path, {
      ...init,
      signal: init?.signal ?? (isRead && typeof AbortSignal.timeout === "function" ? AbortSignal.timeout(READ_TIMEOUT_MS) : undefined),
      headers: { "Content-Type": "application/json", "X-Servix-Workspace": workspaceId(), ...(init?.headers ?? {}) },
    });
  } catch (e) {
    if (e instanceof DOMException && e.name === "TimeoutError")
      throw new ApiError(0, { error: "timeout", message: "The Servix server is taking too long to respond. Please try again in a moment." });
    throw new ApiError(0, { error: "offline", message: "Can't reach the Servix server. Check your connection and try again." });
  }
  const text = await res.text();
  let body: unknown = null;
  try { body = text ? JSON.parse(text) : null; } catch { body = null; }
  if (!res.ok) throw new ApiError(res.status, (body as ApiErrorBody) ?? null);
  if (res.status === 202 && !accept202) throw new ApiError(202, body as ApiErrorBody);
  return body as T;
}

const post = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });

export const api = {
  threads: () => call<{ items: ThreadSummary[]; count: number }>("/api/threads"),
  thread: (id: string) => call<{ thread: ThreadView; record: TicketRecord | null }>(`/api/threads/${encodeURIComponent(id)}`),
  remove: (id: string) => call<{ deleted: string }>(`/api/threads/${encodeURIComponent(id)}`, { method: "DELETE" }),
  samples: () => call<{ items: SampleInfo[]; count: number; notice: string }>("/api/samples"),
  sample: (id: string) => call<{ thread: ThreadView; notice: string }>(`/api/samples/${encodeURIComponent(id)}`),
  readSample: (id: string) => call<ReadSampleResponse>(`/api/samples/${encodeURIComponent(id)}`, { method: "POST" }, true),
  process: (id: string) => call<TicketRecord & { thread: ThreadView }>("/api/process", post({ thread_id: id })),
  tickets: () => call<{ items: TicketRecord[] }>("/api/tickets"),
  handover: (id: string, action: "take" | "release", note?: string) =>
    call<{ thread_id: string; handover: Handover; notice: string }>(`/api/tickets/${encodeURIComponent(id)}/handover`, post({ action, note })),
  metrics: () => call<MetricsResponse>("/api/metrics"),
  setSalesStatus: (id: string, status: SalesStatus) =>
    call<{ thread_id: string; sales: SalesOpportunity; notice: string }>(`/api/sales/${encodeURIComponent(id)}`, post({ status })),
};
