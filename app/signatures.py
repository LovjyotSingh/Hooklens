"""Webhook signature checks for common providers, all constant-time.

Timestamps are judged against when Hooklens *received* the request, which is when the
provider's own server would have checked it, so replaying an old capture still verifies honestly.
"""

import base64
import hashlib
import hmac
from dataclasses import dataclass
from datetime import datetime

TOLERANCE_S = 300


@dataclass(frozen=True)
class VerifyResult:
    valid: bool
    reason: str
    header: str
    age_seconds: int | None = None


def _get(headers: list[list[str]], name: str) -> str | None:
    lowered = name.lower()
    return next((value for key, value in headers if key.lower() == lowered), None)


def _hmac_hex(secret: str, message: bytes) -> str:
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def _matches(expected: str, candidates: list[str]) -> bool:
    # Check every candidate so the time taken doesn't reveal which one matched.
    found = False
    for candidate in candidates:
        found |= hmac.compare_digest(expected.encode(), candidate.strip().lower().encode())
    return found


def _timed(header: str, signed_ok: bool, timestamp: int, received_at: datetime) -> VerifyResult:
    age = int(received_at.timestamp()) - timestamp
    if not signed_ok:
        return VerifyResult(False, "Signature does not match this secret", header, age)
    if abs(age) > TOLERANCE_S:
        return VerifyResult(
            False,
            f"Signature matches, but the timestamp was {age} s old when received "
            f"(providers allow {TOLERANCE_S} s)",
            header,
            age,
        )
    return VerifyResult(
        True, f"Signature matches; timestamp {age} s old when received", header, age
    )


def _github(secret: str, headers: list[list[str]], body: bytes) -> VerifyResult:
    header = "X-Hub-Signature-256"
    value = _get(headers, header)
    if not value:
        return VerifyResult(False, f"Missing {header} header", header)
    algo, _, given = value.partition("=")
    if algo != "sha256" or not given:
        return VerifyResult(False, f"Malformed {header} header", header)
    ok = _matches(_hmac_hex(secret, body), [given])
    return VerifyResult(
        ok, "Signature matches" if ok else "Signature does not match this secret", header
    )


def _stripe(
    secret: str, headers: list[list[str]], body: bytes, received_at: datetime
) -> VerifyResult:
    header = "Stripe-Signature"
    value = _get(headers, header)
    if not value:
        return VerifyResult(False, f"Missing {header} header", header)
    pairs = [part.split("=", 1) for part in value.split(",") if "=" in part]
    timestamps = [v for k, v in pairs if k.strip() == "t"]
    v1 = [v for k, v in pairs if k.strip() == "v1"]
    if len(timestamps) != 1 or not timestamps[0].strip().isdigit() or not v1:
        return VerifyResult(False, f"Malformed {header} header", header)
    timestamp = int(timestamps[0])
    ok = _matches(_hmac_hex(secret, f"{timestamp}.".encode() + body), v1)
    return _timed(header, ok, timestamp, received_at)


def _slack(
    secret: str, headers: list[list[str]], body: bytes, received_at: datetime
) -> VerifyResult:
    header = "X-Slack-Signature"
    value = _get(headers, header)
    raw_ts = _get(headers, "X-Slack-Request-Timestamp")
    if not value or not raw_ts:
        return VerifyResult(False, f"Missing {header} or X-Slack-Request-Timestamp header", header)
    version, _, given = value.partition("=")
    if version != "v0" or not given or not raw_ts.strip().isdigit():
        return VerifyResult(False, f"Malformed {header} header", header)
    timestamp = int(raw_ts)
    ok = _matches(_hmac_hex(secret, f"v0:{timestamp}:".encode() + body), [given])
    return _timed(header, ok, timestamp, received_at)


def _shopify(secret: str, headers: list[list[str]], body: bytes) -> VerifyResult:
    header = "X-Shopify-Hmac-Sha256"
    value = _get(headers, header)
    if not value:
        return VerifyResult(False, f"Missing {header} header", header)
    expected = base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest())
    ok = hmac.compare_digest(expected, value.strip().encode())
    return VerifyResult(
        ok, "Signature matches" if ok else "Signature does not match this secret", header
    )


def verify(
    provider: str, secret: str, headers: list[list[str]], body: bytes, received_at: datetime
) -> VerifyResult:
    match provider:
        case "github":
            return _github(secret, headers, body)
        case "stripe":
            return _stripe(secret, headers, body, received_at)
        case "slack":
            return _slack(secret, headers, body, received_at)
        case "shopify":
            return _shopify(secret, headers, body)
    raise ValueError(f"Unknown provider {provider!r}")
