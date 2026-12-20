export interface HookCreated {
  id: string;
  name: string | null;
  token: string;
  capture_url: string;
  dashboard_url: string;
  created_at: string;
  expires_at: string;
}

export interface HookInfo {
  id: string;
  name: string | null;
  capture_url: string;
  created_at: string;
  expires_at: string;
  last_request_at: string | null;
  request_count: number;
}

export interface RequestSummary {
  id: string;
  method: string;
  path: string;
  query: string;
  content_type: string | null;
  body_size: number;
  ip: string | null;
  received_at: string;
}

export interface RequestDetail extends RequestSummary {
  headers: [string, string][];
  body_base64: string;
  text: string | null;
}

export type Provider = "github" | "stripe" | "slack" | "shopify";

export interface VerifyResult {
  valid: boolean;
  reason: string;
  header: string;
  age_seconds: number | null;
}

export interface ReplayResult {
  status: number;
  duration_ms: number;
  headers: [string, string][];
  body_preview: string;
  truncated: boolean;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function call<T>(path: string, init: RequestInit = {}, token?: string): Promise<T> {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body) headers.set("Content-Type", "application/json");
  const response = await fetch(path, { ...init, headers, cache: "no-store" });
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") message = body.detail;
      else if (Array.isArray(body.detail) && body.detail[0]?.msg) message = body.detail[0].msg;
    } catch {
      /* not JSON */
    }
    throw new ApiError(response.status, message);
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}

export const api = {
  createHook: (name: string | null) =>
    call<HookCreated>("/api/hooks", { method: "POST", body: JSON.stringify({ name }) }),
  getHook: (id: string, token: string) => call<HookInfo>(`/api/hooks/${id}`, {}, token),
  deleteHook: (id: string, token: string) => call<void>(`/api/hooks/${id}`, { method: "DELETE" }, token),
  getRequest: (id: string, rid: string, token: string) =>
    call<RequestDetail>(`/api/hooks/${id}/requests/${rid}`, {}, token),
  deleteRequest: (id: string, rid: string, token: string) =>
    call<void>(`/api/hooks/${id}/requests/${rid}`, { method: "DELETE" }, token),
  clearRequests: (id: string, token: string) =>
    call<void>(`/api/hooks/${id}/requests`, { method: "DELETE" }, token),
  verify: (id: string, rid: string, token: string, provider: Provider, secret: string) =>
    call<VerifyResult>(
      `/api/hooks/${id}/requests/${rid}/verify`,
      { method: "POST", body: JSON.stringify({ provider, secret }) },
      token,
    ),
  replay: (id: string, rid: string, token: string, url: string) =>
    call<ReplayResult>(
      `/api/hooks/${id}/requests/${rid}/replay`,
      { method: "POST", body: JSON.stringify({ url }) },
      token,
    ),
};

/** Poll the list with If-None-Match; returns null when nothing changed. */
export async function listRequests(
  id: string,
  token: string,
  etag: string | null,
): Promise<{ items: RequestSummary[]; etag: string | null } | null> {
  const headers: Record<string, string> = { Authorization: `Bearer ${token}` };
  if (etag) headers["If-None-Match"] = etag;
  const response = await fetch(`/api/hooks/${id}/requests`, { headers, cache: "no-store" });
  if (response.status === 304) return null;
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      message = (await response.json()).detail ?? message;
    } catch {
      /* not JSON */
    }
    throw new ApiError(response.status, message);
  }
  const body = (await response.json()) as { items: RequestSummary[] };
  return { items: body.items, etag: response.headers.get("ETag") };
}
