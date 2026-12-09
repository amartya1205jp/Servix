// Browser-local preferences behind a tiny interface (no sign-in by design: the cockpit opens
// without an account).
// Stored here: the anonymous workspace id and whether the product tour was completed. No cookies,
// no analytics, no tracking (see the Cookie Policy page).
export interface PreferenceStore {
  get(key: string): string | null;
  set(key: string, value: string): void;
  remove(key: string): void;
}

const memory = new Map<string, string>();
const local: PreferenceStore = {
  get: (k) => { try { return window.localStorage.getItem(k); } catch { return memory.get(k) ?? null; } },
  set: (k, v) => { try { window.localStorage.setItem(k, v); } catch { memory.set(k, v); } },
  remove: (k) => { try { window.localStorage.removeItem(k); } catch { memory.delete(k); } },
};

export const prefs: PreferenceStore = local;

const WS_KEY = "servix.workspace.v1";
export function workspaceId(): string {
  let id = prefs.get(WS_KEY);
  if (!id || !/^[A-Za-z0-9-]{16,64}$/.test(id)) {
    id = (crypto.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}-ws`).replace(/[^A-Za-z0-9-]/g, "");
    prefs.set(WS_KEY, id);
  }
  return id;
}

const TOUR_KEY = "servix.tour.v1";
export const tourState = {
  completed: () => prefs.get(TOUR_KEY) === "done",
  complete: () => prefs.set(TOUR_KEY, "done"),
  reset: () => prefs.remove(TOUR_KEY),
};
