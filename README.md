# Hooklens

**Catch, inspect, verify and replay webhooks. No sign-up.**

Live: **[hooklens-black.vercel.app](https://hooklens-black.vercel.app)** · API docs: [/api/docs](https://hooklens-black.vercel.app/api/docs)

Create a hook and you get a public capture URL and a private dashboard. Point GitHub, Stripe, Slack, Shopify or `curl` at the URL and every request shows up in the dashboard within two seconds.

- **Inspect:** method, path, query, headers in order (repeats kept), and the exact body bytes. JSON is formatted and highlighted, form posts become a field table, binary bodies get a hex view.
- **Verify:** check a GitHub, Stripe, Slack or Shopify signature against your secret. Stripe and Slack timestamps are judged at the moment Hooklens received the request, the same way the provider's own check would.
- **Replay:** resend a capture to any public URL and see the status, timing, headers and body. For localhost, copy it as a cURL command (binary bodies survive through base64).
- **Try it in one click:** "Send test request" posts a GitHub-style signed payload (secret `hooklens-demo`) so Verify can be tried straight away.

## Stack

| Layer | Choice |
| --- | --- |
| API | Python 3.13, FastAPI, Pydantic v2 |
| Data | PostgreSQL (Neon) via SQLAlchemy 2 async + asyncpg, Alembic migrations |
| Outbound HTTP | httpx with a custom SSRF guard |
| Web | React 19, TypeScript, Vite, self-hosted Geist fonts |
| Hosting | One Vercel project: the FastAPI app runs as a Python function, the React build is served from the CDN, a daily Vercel cron cleans up |
| Quality | pytest against a real Postgres, Vitest, Ruff, GitHub Actions |

## Security

Every rule below has a test.

- **Dashboard keys.** Each hook gets a 256-bit random token. Only its SHA-256 hash is stored, it is compared in constant time, and it travels as a Bearer header. In the dashboard link it sits in the URL fragment (`#t=…`), which browsers never send to servers, so it can't end up in access logs or `Referer` headers.
- **Replay can't reach internal networks (SSRF).** Only `http`/`https`, no credentials in the URL. The host is resolved first and *every* DNS answer must be a public address: loopback, private ranges, link-local and cloud metadata (`169.254.169.254`), carrier-grade NAT, multicast, reserved, IPv4-mapped IPv6 and NAT64-embedded addresses are refused. The connection is then pinned to the checked IP (the original host still goes in the `Host` header and TLS SNI, so certificates are verified), which defeats DNS rebinding. Redirects are reported, never followed. 10 s timeout, 64 KB response preview.
- **Exact rate limits on a serverless platform.** Instances share no memory, so limits live in Postgres. A transaction-scoped advisory lock per key serializes concurrent hits, so "60 per minute" means 60, not roughly 60. Counting is separate from stored rows, so trimming or clearing requests can't reset a limit. Hook creation is limited per IP, and the IP is stored only as a keyed HMAC.
- **Untrusted payloads stay inert.** Bodies are stored as bytes and rendered as text through React, never as HTML. A strict Content-Security-Policy (`script-src 'self'`, no inline scripts, no `data:` fonts) backs that up.
- **No platform leaks.** Headers added by the hosting platform (`x-vercel-*`, including any OIDC token header, `x-forwarded-*`, `x-real-ip`) are stripped before a request is stored, so a hook owner never sees them.
- **Signature secrets are never kept.** They are used for one check and not stored or logged.
- **Bounded storage.** Bodies over 1 MB get `413` (checked while streaming, so a missing or false `Content-Length` doesn't help). Each hook keeps its newest 100 requests and 2 MB, trimmed in one SQL statement with window functions. At most 200 hooks are active at once, and hooks expire after 7 days: they are hidden immediately, purged lazily on the next hook creation and by a daily cron behind `CRON_SECRET`.

## Limits

| What | Limit |
| --- | --- |
| Request body | 1 MB |
| Captures per hook | 60 per minute |
| Stored per hook | newest 100 requests, 2 MB |
| Replays per hook | 10 per minute |
| New hooks per IP | 10 per hour |
| Hook lifetime | 7 days |

## API

Interactive docs at [`/api/docs`](https://hooklens-black.vercel.app/api/docs). In short:

```text
POST   /api/hooks                                  create a hook → id, token, capture_url, dashboard_url
GET    /api/hooks/{id}                             hook info               (Bearer token)
DELETE /api/hooks/{id}                             delete hook + requests  (Bearer token)
GET    /api/hooks/{id}/requests                    newest first, ETag / 304 for cheap polling
GET    /api/hooks/{id}/requests/{rid}              headers, base64 body, UTF-8 text or null
POST   /api/hooks/{id}/requests/{rid}/verify       {"provider": "github", "secret": "…"}
POST   /api/hooks/{id}/requests/{rid}/replay       {"url": "https://…"}
ANY    /h/{id}[/any/path]                          capture
```

## Run it locally

Needs [uv](https://docs.astral.sh/uv/), Node 24 and Docker.

```bash
docker run -d --name hooklens-pg -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=hooklens \
  -p 127.0.0.1:5433:5432 postgres:17-alpine
docker exec hooklens-pg psql -U postgres -c "CREATE DATABASE hooklens_test"

uv sync
uv run alembic upgrade head
(cd web && npm ci && npm run build)
uv run uvicorn app.main:app --port 8000      # http://localhost:8000
```

For frontend work, `cd web && npm run dev` proxies `/api` and `/h` to port 8000.

## Tests

```bash
uv run pytest            # 83 tests against a real Postgres
cd web && npm test       # 13 Vitest tests
```

CI runs both, plus Ruff and an Alembic check that the migrations match the models.

## Layout

```text
app/
  main.py         FastAPI app, security headers, static frontend
  routes/         capture, hooks, requests (+ verify, replay), cron
  ssrf.py         target checks after DNS resolution
  replay.py       pinned-IP replays with httpx
  signatures.py   GitHub / Stripe / Slack / Shopify checks
  ratelimit.py    Postgres sliding-window limiter
  security.py     tokens, keyed hashes, header filtering
migrations/       Alembic
tests/            pytest
web/              React + Vite dashboard
```

## License

© 2026 Lovjyot Singh. All rights reserved.

This is my own work, published so that recruiters and reviewers can read it. It is not open source. You may not copy, reuse, modify or redistribute this code or its design, in whole or in part, without my written permission. To ask, contact me through [lovjyotsingh.github.io](https://lovjyotsingh.github.io).

Copies made without permission will be reported to GitHub with a DMCA takedown notice. GitHub removes infringing copies and can suspend accounts that infringe repeatedly.

GitHub's Terms of Service let anyone view and fork this public repository on GitHub. Any other use needs my permission. Full terms: [LICENSE](LICENSE).
