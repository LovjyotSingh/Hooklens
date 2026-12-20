import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { RequestView } from "../components/RequestView";
import { CopyButton, Icon, Logo, MethodPill, navigate } from "../components/ui";
import { api, ApiError, listRequests, type HookInfo, type RequestDetail, type RequestSummary } from "../lib/api";
import { expiresIn, formatBytes, timeAgo } from "../lib/format";
import { findHook, forgetHook, saveHook } from "../lib/store";

export const DEMO_SECRET = "hooklens-demo";
const POLL_MS = 2000;

type Status = "loading" | "ready" | "no-token" | "not-found" | "unauthorized";

/** Pick the token from #t=… (then drop it from the address bar) or from this browser's saved hooks. */
function takeToken(id: string): string | null {
  const fromHash = new URLSearchParams(window.location.hash.slice(1)).get("t");
  if (fromHash) {
    saveHook({ id, token: fromHash, name: findHook(id)?.name ?? null, expiresAt: new Date(Date.now() + 7 * 864e5).toISOString() });
    window.history.replaceState(null, "", `/d/${id}`);
    return fromHash;
  }
  return findHook(id)?.token ?? null;
}

async function hmacHex(secret: string, body: string): Promise<string> {
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(body));
  return Array.from(new Uint8Array(sig), (b) => b.toString(16).padStart(2, "0")).join("");
}

export function Dashboard({ id }: { id: string }) {
  const [token, setToken] = useState<string | null>(() => takeToken(id));
  const [status, setStatus] = useState<Status>(token ? "loading" : "no-token");
  const [info, setInfo] = useState<HookInfo | null>(null);
  const [items, setItems] = useState<RequestSummary[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [live, setLive] = useState(true);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [follow, setFollow] = useState(true);
  const [showDetail, setShowDetail] = useState(false);
  const [now, setNow] = useState(() => new Date());
  const [sending, setSending] = useState(false);
  const etag = useRef<string | null>(null);
  const cache = useRef(new Map<string, RequestDetail>());

  const fail = useCallback(
    (err: unknown) => {
      if (err instanceof ApiError && err.status === 404) {
        forgetHook(id);
        setStatus("not-found");
        return true;
      }
      if (err instanceof ApiError && err.status === 401) {
        setStatus("unauthorized");
        return true;
      }
      return false;
    },
    [id],
  );

  useEffect(() => {
    if (!token) return;
    api
      .getHook(id, token)
      .then((hook) => {
        setInfo(hook);
        saveHook({ id, token, name: hook.name, expiresAt: hook.expires_at });
        setStatus("ready");
      })
      .catch(fail);
  }, [id, token, fail]);

  useEffect(() => {
    if (!token || status === "not-found" || status === "unauthorized") return;
    let stopped = false;
    let timer = 0;
    const tick = async () => {
      if (!document.hidden) {
        try {
          const result = await listRequests(id, token, etag.current);
          if (result) {
            etag.current = result.etag;
            setItems(result.items);
          }
          setLoaded(true);
          setLive(true);
        } catch (err) {
          if (fail(err)) return;
          setLive(false);
        }
      }
      setNow(new Date());
      if (!stopped) timer = window.setTimeout(tick, POLL_MS);
    };
    void tick();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [id, token, status, fail]);

  useEffect(() => {
    const first = items[0];
    if (!first) {
      setSelectedId(null);
      return;
    }
    if (follow || !items.some((r) => r.id === selectedId)) setSelectedId(first.id);
  }, [items, follow, selectedId]);

  const selected = useMemo(() => items.find((r) => r.id === selectedId) ?? null, [items, selectedId]);
  const captureUrl = info?.capture_url ?? `${window.location.origin}/h/${id}`;

  async function sendTest() {
    setSending(true);
    const body = JSON.stringify({ event: "test.ping", sent_from: "Hooklens dashboard", at: new Date().toISOString() });
    try {
      const signature = `sha256=${await hmacHex(DEMO_SECRET, body)}`;
      await fetch(`/h/${id}/test`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Hub-Signature-256": signature, "X-Hooklens-Test": "1" },
        body,
      });
      setFollow(true);
    } finally {
      setSending(false);
    }
  }

  async function removeRequest(rid: string) {
    if (!token) return;
    await api.deleteRequest(id, rid, token).catch(fail);
    cache.current.delete(rid);
    etag.current = null;
    setItems((current) => current.filter((r) => r.id !== rid));
    setShowDetail(false);
  }

  async function clearAll() {
    if (!token || !window.confirm("Delete every captured request on this hook?")) return;
    await api.clearRequests(id, token).catch(fail);
    cache.current.clear();
    etag.current = null;
    setItems([]);
  }

  async function deleteHook() {
    if (!token || !window.confirm("Delete this hook and everything it captured? This cannot be undone.")) return;
    await api.deleteHook(id, token).catch(fail);
    forgetHook(id);
    navigate("/");
  }

  if (status === "no-token" || status === "unauthorized" || status === "not-found") {
    return (
      <Gate
        id={id}
        status={status}
        onToken={(t) => {
          saveHook({ id, token: t, name: null, expiresAt: new Date(Date.now() + 7 * 864e5).toISOString() });
          setToken(t);
          setStatus("loading");
        }}
      />
    );
  }

  return (
    <div className="dash">
      <header className="dash-top">
        <div className="crumbs">
          <Logo />
          <span className="slash">/</span>
          <span className="hook-name">{info?.name ?? id}</span>
        </div>
        <div className="dash-meta">
          <span className={`live ${live ? "on" : "off"}`} title={live ? "Checking for new requests every 2 s" : "Reconnecting…"}>
            <Icon name="live" size={10} />
            {live ? "Live" : "Offline"}
          </span>
          {info && <span className="muted hide-sm">Expires in {expiresIn(info.expires_at, now)}</span>}
          <button type="button" className="btn ghost danger" onClick={deleteHook}>
            <Icon name="trash" />
            <span className="hide-sm">Delete hook</span>
          </button>
        </div>
      </header>

      <section className="urlbar">
        <span className="label">Send requests to</span>
        <code className="capture-url">{captureUrl}</code>
        <div className="urlbar-actions">
          <CopyButton value={captureUrl} label="Copy URL" />
          <button type="button" className="btn ghost" onClick={sendTest} disabled={sending}>
            {sending ? "Sending…" : "Send test request"}
          </button>
          {token && (
            <CopyButton
              value={`${window.location.origin}/d/${id}#t=${token}`}
              label="Copy dashboard link"
              className="hide-sm"
            />
          )}
        </div>
      </section>

      <div className={`workspace ${showDetail ? "show-detail" : ""}`}>
        <aside className="list">
          <div className="list-head">
            <span>
              Requests {loaded && <span className="muted">{items.length}</span>}
            </span>
            {items.length > 0 && (
              <button type="button" className="link" onClick={clearAll}>
                Clear
              </button>
            )}
          </div>
          {!loaded ? (
            <p className="list-empty muted">Loading requests…</p>
          ) : items.length === 0 ? (
            <p className="list-empty muted">Nothing yet. Requests appear here within 2 seconds.</p>
          ) : (
            <ul>
              {items.map((r) => (
                <li key={r.id}>
                  <button
                    type="button"
                    className={r.id === selectedId ? "active" : ""}
                    onClick={() => {
                      setSelectedId(r.id);
                      setFollow(r.id === items[0]?.id);
                      setShowDetail(true);
                    }}
                  >
                    <MethodPill method={r.method} />
                    <span className="req-path mono">
                      {r.path}
                      {r.query && <span className="muted">?{r.query}</span>}
                    </span>
                    <span className="req-meta muted">
                      {timeAgo(r.received_at, now)} · {formatBytes(r.body_size)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </aside>

        <section className="detail">
          {selected && token ? (
            <RequestView
              key={selected.id}
              hookId={id}
              token={token}
              summary={selected}
              cache={cache.current}
              now={now}
              onBack={() => setShowDetail(false)}
              onDelete={() => removeRequest(selected.id)}
            />
          ) : loaded ? (
            <Waiting captureUrl={captureUrl} onSend={sendTest} sending={sending} />
          ) : null}
        </section>
      </div>
    </div>
  );
}

function Waiting({ captureUrl, onSend, sending }: { captureUrl: string; onSend: () => void; sending: boolean }) {
  const curl = `curl -X POST ${captureUrl} \\\n  -H 'Content-Type: application/json' \\\n  -d '{"hello": "world"}'`;
  return (
    <div className="waiting">
      <div className="pulse" aria-hidden="true" />
      <h2>Waiting for the first request…</h2>
      <p className="muted">
        Paste the URL above into GitHub, Stripe or any service's webhook settings, or try it from a terminal:
      </p>
      <pre className="code">{curl}</pre>
      <div className="row">
        <CopyButton value={curl} label="Copy command" />
        <button type="button" className="btn primary" onClick={onSend} disabled={sending}>
          {sending ? "Sending…" : "Send a test request"}
        </button>
      </div>
      <p className="muted small">Test requests are signed GitHub-style with the secret “{DEMO_SECRET}”, so you can try Verify.</p>
    </div>
  );
}

function Gate({ id, status, onToken }: { id: string; status: Status; onToken: (token: string) => void }) {
  const [link, setLink] = useState("");
  const title =
    status === "not-found" ? "This hook doesn't exist or has expired" : status === "unauthorized" ? "This link's key doesn't match" : "Open this hook with its private link";
  return (
    <div className="gate">
      <Logo />
      <h1>{title}</h1>
      {status === "not-found" ? (
        <p className="muted">Hooks delete themselves 7 days after they're created.</p>
      ) : (
        <>
          <p className="muted">
            Dashboards are opened with the private link shown when the hook was created (it ends in <code>#t=…</code>).
          </p>
          <form
            className="create"
            onSubmit={(e) => {
              e.preventDefault();
              const token = new URLSearchParams(link.split("#")[1] ?? "").get("t");
              if (token && link.includes(`/d/${id}`)) onToken(token);
            }}
          >
            <input value={link} onChange={(e) => setLink(e.target.value)} placeholder={`…/d/${id}#t=…`} aria-label="Private link" />
            <button className="btn primary">Open</button>
          </form>
        </>
      )}
      <button type="button" className="btn ghost" onClick={() => navigate("/")}>
        Create a new hook
      </button>
    </div>
  );
}
