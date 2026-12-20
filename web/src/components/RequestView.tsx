import { useEffect, useMemo, useState } from "react";
import { api, ApiError, type Provider, type ReplayResult, type RequestDetail, type RequestSummary, type VerifyResult } from "../lib/api";
import { buildCurl } from "../lib/curl";
import { clockTime, formatBytes, timeAgo } from "../lib/format";
import { base64ToBytes, hexDump } from "../lib/hex";
import { prettyJson, tokenizeJson } from "../lib/json";
import { getCurlBase, setCurlBase } from "../lib/store";
import { CopyButton, Icon, MethodPill } from "./ui";

type Tab = "body" | "headers" | "query" | "verify" | "replay";

interface Props {
  hookId: string;
  token: string;
  summary: RequestSummary;
  cache: Map<string, RequestDetail>;
  now: Date;
  onBack: () => void;
  onDelete: () => void;
}

export function RequestView({ hookId, token, summary, cache, now, onBack, onDelete }: Props) {
  const [detail, setDetail] = useState<RequestDetail | null>(() => cache.get(summary.id) ?? null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("body");

  useEffect(() => {
    if (detail) return;
    let cancelled = false;
    api
      .getRequest(hookId, summary.id, token)
      .then((d) => {
        cache.set(d.id, d);
        if (!cancelled) setDetail(d);
      })
      .catch((err) => !cancelled && setError(err instanceof ApiError ? err.message : "Could not load this request"));
    return () => {
      cancelled = true;
    };
  }, [hookId, summary.id, token, cache, detail]);

  const params = useMemo(() => Array.from(new URLSearchParams(summary.query)), [summary.query]);
  const curl = detail
    ? buildCurl(
        { method: detail.method, path: detail.path, query: detail.query, headers: detail.headers, text: detail.text, bodyBase64: detail.body_base64 },
        getCurlBase(),
      )
    : "";

  return (
    <article className="request">
      <div className="request-head">
        <button type="button" className="btn ghost back" onClick={onBack} aria-label="Back to requests">
          <Icon name="back" />
        </button>
        <div className="request-title">
          <MethodPill method={summary.method} />
          <span className="mono request-path">
            {summary.path}
            {summary.query && <span className="muted">?{summary.query}</span>}
          </span>
        </div>
        <div className="request-actions">
          <CopyButton value={curl} label="Copy as cURL" />
          <button type="button" className="btn ghost danger" onClick={onDelete} aria-label="Delete request">
            <Icon name="trash" />
          </button>
        </div>
      </div>
      <p className="request-meta muted">
        <span>{clockTime(summary.received_at)}</span>
        <span>{timeAgo(summary.received_at, now)}</span>
        <span>{formatBytes(summary.body_size)}</span>
        {summary.content_type && <span className="mono">{summary.content_type}</span>}
        {summary.ip && <span>from {summary.ip}</span>}
      </p>

      <div className="tabs" role="tablist">
        {(["body", "headers", "query", "verify", "replay"] as Tab[]).map((t) => (
          <button key={t} type="button" role="tab" aria-selected={tab === t} className={tab === t ? "active" : ""} onClick={() => setTab(t)}>
            {t[0]!.toUpperCase() + t.slice(1)}
            {t === "headers" && detail && <span className="count">{detail.headers.length}</span>}
            {t === "query" && params.length > 0 && <span className="count">{params.length}</span>}
          </button>
        ))}
      </div>

      <div className="panel">
        {error && <p className="error">{error}</p>}
        {!detail && !error && <p className="muted">Loading…</p>}
        {detail && tab === "body" && <BodyPanel detail={detail} />}
        {detail && tab === "headers" && <Pairs rows={detail.headers} empty="No headers" />}
        {tab === "query" && <Pairs rows={params} empty="No query parameters" />}
        {detail && tab === "verify" && <VerifyPanel hookId={hookId} token={token} detail={detail} />}
        {detail && tab === "replay" && <ReplayPanel hookId={hookId} token={token} detail={detail} />}
      </div>
    </article>
  );
}

function BodyPanel({ detail }: { detail: RequestDetail }) {
  const [raw, setRaw] = useState(false);
  if (detail.body_size === 0) return <p className="muted">Empty body</p>;
  if (detail.text === null) {
    return (
      <>
        <p className="muted small">Binary body, shown as hex.</p>
        <pre className="code hex">{hexDump(base64ToBytes(detail.body_base64))}</pre>
      </>
    );
  }
  const pretty = prettyJson(detail.text);
  const form = (detail.content_type ?? "").includes("application/x-www-form-urlencoded")
    ? Array.from(new URLSearchParams(detail.text))
    : null;
  return (
    <>
      <div className="row between">
        {(pretty || form) && (
          <div className="toggle">
            <button type="button" className={!raw ? "active" : ""} onClick={() => setRaw(false)}>
              {pretty ? "Pretty" : "Fields"}
            </button>
            <button type="button" className={raw ? "active" : ""} onClick={() => setRaw(true)}>
              Raw
            </button>
          </div>
        )}
        <CopyButton value={detail.text} label="Copy body" />
      </div>
      {!raw && pretty ? (
        <pre className="code json">
          {tokenizeJson(pretty).map((token, i) =>
            token.kind === "plain" ? token.text : <span key={i} className={`j-${token.kind}`}>{token.text}</span>,
          )}
        </pre>
      ) : !raw && form ? (
        <Pairs rows={form} empty="No fields" />
      ) : (
        <pre className="code">{detail.text}</pre>
      )}
    </>
  );
}

function Pairs({ rows, empty }: { rows: [string, string][]; empty: string }) {
  if (rows.length === 0) return <p className="muted">{empty}</p>;
  return (
    <table className="pairs">
      <tbody>
        {rows.map(([name, value], i) => (
          <tr key={`${name}-${i}`}>
            <th className="mono">{name}</th>
            <td className="mono">{value}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const PROVIDERS: { id: Provider; label: string; header: string }[] = [
  { id: "github", label: "GitHub", header: "x-hub-signature-256" },
  { id: "stripe", label: "Stripe", header: "stripe-signature" },
  { id: "slack", label: "Slack", header: "x-slack-signature" },
  { id: "shopify", label: "Shopify", header: "x-shopify-hmac-sha256" },
];

function VerifyPanel({ hookId, token, detail }: { hookId: string; token: string; detail: RequestDetail }) {
  const detected = PROVIDERS.find((p) => detail.headers.some(([k]) => k === p.header))?.id ?? "github";
  const [provider, setProvider] = useState<Provider>(detected);
  const [secret, setSecret] = useState("");
  const [result, setResult] = useState<VerifyResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function run() {
    setBusy(true);
    setError(null);
    try {
      setResult(await api.verify(hookId, detail.id, token, provider, secret));
    } catch (err) {
      setResult(null);
      setError(err instanceof ApiError ? err.message : "Could not verify");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        void run();
      }}
    >
      <div className="segmented" role="radiogroup" aria-label="Provider">
        {PROVIDERS.map((p) => (
          <button key={p.id} type="button" role="radio" aria-checked={provider === p.id} className={provider === p.id ? "active" : ""} onClick={() => setProvider(p.id)}>
            {p.label}
          </button>
        ))}
      </div>
      <label className="field">
        <span>Signing secret</span>
        <input type="password" autoComplete="off" spellCheck={false} value={secret} onChange={(e) => setSecret(e.target.value)} placeholder="whsec_… or your webhook secret" required maxLength={512} />
      </label>
      <div className="row">
        <button className="btn primary" disabled={busy || !secret}>
          {busy ? "Checking…" : "Verify signature"}
        </button>
      </div>
      {result && (
        <div className={`result ${result.valid ? "ok" : "bad"}`}>
          <strong>{result.valid ? "Valid" : "Not valid"}</strong>
          <span>{result.reason}</span>
          <span className="muted small mono">{result.header}</span>
        </div>
      )}
      {error && <p className="error">{error}</p>}
      <p className="muted small">The secret is sent once over HTTPS to check this request. It is never stored or logged.</p>
    </form>
  );
}

function ReplayPanel({ hookId, token, detail }: { hookId: string; token: string; detail: RequestDetail }) {
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ReplayResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [base, setBase] = useState(getCurlBase);

  async function run() {
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      setResult(await api.replay(hookId, detail.id, token, url.trim()));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Replay failed");
    } finally {
      setBusy(false);
    }
  }

  const curl = buildCurl(
    { method: detail.method, path: detail.path, query: detail.query, headers: detail.headers, text: detail.text, bodyBase64: detail.body_base64 },
    base,
  );

  return (
    <div className="stack">
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          void run();
        }}
      >
        <label className="field">
          <span>Resend to a public URL</span>
          <div className="row nowrap">
            <input type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://your-app.example.com/webhooks" required />
            <button className="btn primary" disabled={busy || !url}>
              {busy ? "Sending…" : "Replay"}
            </button>
          </div>
        </label>
        <p className="muted small">Private, loopback and cloud-metadata addresses are refused. Redirects are not followed.</p>
      </form>

      {error && <p className="error">{error}</p>}
      {result && (
        <div className="replay-result">
          <p>
            <span className={`status s${String(result.status)[0]}`}>{result.status}</span>
            <span className="muted"> in {result.duration_ms} ms</span>
          </p>
          <details>
            <summary>Response headers ({result.headers.length})</summary>
            <Pairs rows={result.headers} empty="No headers" />
          </details>
          <pre className="code">{result.body_preview || "(empty body)"}</pre>
          {result.truncated && <p className="muted small">Preview cut at 64 KB.</p>}
        </div>
      )}

      <div className="divider" />
      <label className="field">
        <span>Or replay to your machine with cURL</span>
        <input
          value={base}
          onChange={(e) => {
            setBase(e.target.value);
            setCurlBase(e.target.value);
          }}
          aria-label="cURL base URL"
        />
      </label>
      <pre className="code">{curl}</pre>
      <div className="row">
        <CopyButton value={curl} label="Copy cURL" />
      </div>
    </div>
  );
}
