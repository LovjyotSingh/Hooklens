import { useState, type MouseEvent } from "react";
import { Icon, Logo, navigate } from "../components/ui";
import { api, ApiError } from "../lib/api";
import { expiresIn } from "../lib/format";
import { loadHooks, saveHook } from "../lib/store";

const REPO = "https://github.com/LovjyotSingh/Hooklens";

const FEATURES = [
  {
    title: "Inspect",
    text: "Every method, path, query, header and byte of the body. JSON is formatted, binary gets a hex view.",
  },
  {
    title: "Verify",
    text: "Check GitHub, Stripe, Slack and Shopify signatures against your secret, timestamps included.",
  },
  {
    title: "Replay",
    text: "Resend a capture to your server and see the response, or copy it as cURL for localhost.",
  },
];

function glow(e: MouseEvent<HTMLElement>) {
  const rect = e.currentTarget.getBoundingClientRect();
  e.currentTarget.style.setProperty("--x", `${e.clientX - rect.left}px`);
  e.currentTarget.style.setProperty("--y", `${e.clientY - rect.top}px`);
}

export function Landing() {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const saved = loadHooks();

  async function create() {
    setBusy(true);
    setError(null);
    try {
      const hook = await api.createHook(name.trim() || null);
      saveHook({ id: hook.id, token: hook.token, name: hook.name, expiresAt: hook.expires_at });
      navigate(`/d/${hook.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach Hooklens. Try again.");
      setBusy(false);
    }
  }

  return (
    <div className="landing">
      <header className="topbar">
        <Logo />
        <nav>
          <a href="/api/docs">API</a>
          <a href={REPO} aria-label="Source on GitHub">
            <Icon name="github" size={18} />
          </a>
        </nav>
      </header>

      <main className="hero">
        <p className="eyebrow">Webhook inspector · no sign-up</p>
        <h1>
          Catch, inspect and <em>replay</em> webhooks.
        </h1>
        <p className="lede">
          Point any webhook at a Hooklens URL and watch each request land in real time. Check its signature, resend it
          to your server, or copy it as cURL.
        </p>
        <form
          className="create"
          onSubmit={(e) => {
            e.preventDefault();
            void create();
          }}
        >
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={60}
            placeholder="Name it (optional), e.g. Stripe test"
            aria-label="Hook name"
          />
          <button className="btn primary" disabled={busy}>
            {busy ? "Creating…" : "Create a hook"}
            <Icon name="arrow" />
          </button>
        </form>
        {error && <p className="error">{error}</p>}

        {saved.length > 0 && (
          <section className="saved">
            <h2>Your hooks on this browser</h2>
            <ul>
              {saved.map((h) => (
                <li key={h.id}>
                  <a
                    href={`/d/${h.id}`}
                    onClick={(e) => {
                      e.preventDefault();
                      navigate(`/d/${h.id}`);
                    }}
                  >
                    <span className="saved-name">{h.name ?? h.id}</span>
                    <span className="muted mono">/h/{h.id}</span>
                    <span className="muted">expires in {expiresIn(h.expiresAt)}</span>
                  </a>
                </li>
              ))}
            </ul>
          </section>
        )}

        <section className="features">
          {FEATURES.map((f) => (
            <article key={f.title} className="card glow" onMouseMove={glow}>
              <h3>{f.title}</h3>
              <p>{f.text}</p>
            </article>
          ))}
        </section>

        <section className="facts">
          <p>
            <strong>Private by default.</strong> Your dashboard link carries a 256-bit key in the part of the URL
            browsers never send to servers. Hooklens stores only its SHA-256 hash.
          </p>
          <p>
            <strong>Safe replays.</strong> Replays only reach public addresses. Internal, loopback and cloud metadata
            addresses are refused after DNS resolution, and the connection is pinned to the checked IP.
          </p>
          <p>
            <strong>Short-lived.</strong> Hooks keep the latest 100 requests and delete themselves after 7 days.
          </p>
        </section>
      </main>

      <footer className="footer">
        <span>
          Built by <a href="https://lovjyotsingh.github.io">Lovjyot Singh</a> with FastAPI, Postgres and React.
        </span>
        <a href={REPO}>Source</a>
      </footer>
    </div>
  );
}
