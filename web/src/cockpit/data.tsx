import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, ApiError } from "../lib/api";
import type { MetricsResponse, ReadSampleResponse, SalesStatus, ThreadSummary, ThreadView, TicketRecord } from "../lib/types";

interface CockpitState {
  threads: ThreadSummary[];
  records: Record<string, TicketRecord>;
  metrics: MetricsResponse | null;
  loading: boolean;
  error: string | null;
  processing: Set<string>;
  refresh: () => Promise<void>;
  process: (id: string) => Promise<TicketRecord & { thread: ThreadView }>;
  handover: (id: string, action: "take" | "release") => Promise<string>;
  readSample: (id: string) => Promise<ReadSampleResponse>;
  remove: (id: string) => Promise<void>;
  setSalesStatus: (id: string, status: SalesStatus) => Promise<string>;
}

const Ctx = createContext<CockpitState | null>(null);

export function CockpitProvider({ children }: { children: ReactNode }) {
  const [threads, setThreads] = useState<ThreadSummary[]>([]);
  const [records, setRecords] = useState<Record<string, TicketRecord>>({});
  const [metrics, setMetrics] = useState<MetricsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [processing, setProcessing] = useState<Set<string>>(new Set());

  const refresh = useCallback(async () => {
    try {
      const [t, k, m] = await Promise.all([api.threads(), api.tickets(), api.metrics()]);
      setThreads(t.items);
      setRecords(Object.fromEntries(k.items.map((r) => [r.thread_id, r])));
      setMetrics(m);
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not load your workspace.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);

  const track = useCallback(async <T,>(id: string, fn: () => Promise<T>) => {
    setProcessing((s) => new Set(s).add(id));
    try { return await fn(); } finally {
      setProcessing((s) => { const n = new Set(s); n.delete(id); return n; });
    }
  }, []);

  const process = useCallback((id: string) => track(id, async () => {
    const rec = await api.process(id);
    await refresh();
    return rec;
  }), [track, refresh]);

  const handover = useCallback(async (id: string, action: "take" | "release") => {
    const res = await api.handover(id, action);
    await refresh();
    return res.notice;
  }, [refresh]);

  // Adds a supplied sample to this workspace and reads it with the real pipeline.
  const readSample = useCallback((id: string) => track(id, async () => {
    const res = await api.readSample(id);
    await refresh();
    return res;
  }), [track, refresh]);
  const remove = useCallback(async (id: string) => { await api.remove(id); await refresh(); }, [refresh]);
  // Advisor-set follow-up status of a sales opportunity (workspace only; nobody is notified).
  const setSalesStatus = useCallback(async (id: string, status: SalesStatus) => {
    const res = await api.setSalesStatus(id, status);
    await refresh();
    return res.notice;
  }, [refresh]);

  const value = useMemo(() => ({ threads, records, metrics, loading, error, processing, refresh, process, handover,
    readSample, remove, setSalesStatus }),
  [threads, records, metrics, loading, error, processing, refresh, process, handover, readSample, remove, setSalesStatus]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useCockpit(): CockpitState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useCockpit outside provider");
  return v;
}
