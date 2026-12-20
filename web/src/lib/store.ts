/** Hooks created or opened in this browser. The token never leaves the browser except as a Bearer header. */
export interface SavedHook {
  id: string;
  token: string;
  name: string | null;
  expiresAt: string;
}

const KEY = "hooklens.hooks";
const CURL_BASE_KEY = "hooklens.curlBase";

export function loadHooks(): SavedHook[] {
  try {
    const parsed = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    if (!Array.isArray(parsed)) return [];
    const now = Date.now();
    return parsed.filter(
      (h): h is SavedHook =>
        typeof h?.id === "string" && typeof h?.token === "string" && new Date(h.expiresAt).getTime() > now,
    );
  } catch {
    return [];
  }
}

export function saveHook(hook: SavedHook): void {
  const rest = loadHooks().filter((h) => h.id !== hook.id);
  localStorage.setItem(KEY, JSON.stringify([hook, ...rest].slice(0, 20)));
}

export function forgetHook(id: string): void {
  localStorage.setItem(KEY, JSON.stringify(loadHooks().filter((h) => h.id !== id)));
}

export function findHook(id: string): SavedHook | undefined {
  return loadHooks().find((h) => h.id === id);
}

export function getCurlBase(): string {
  return localStorage.getItem(CURL_BASE_KEY) || "http://localhost:3000";
}

export function setCurlBase(value: string): void {
  localStorage.setItem(CURL_BASE_KEY, value);
}
