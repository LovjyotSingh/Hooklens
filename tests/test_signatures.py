import base64
import hashlib
import hmac
from datetime import UTC, datetime

from app.signatures import verify
from tests.conftest import auth, new_hook

SECRET = "whsec_test_secret"
BODY = b'{"id":"evt_1","type":"payment_intent.succeeded"}'
RECEIVED = datetime(2026, 12, 20, 12, 0, 0, tzinfo=UTC)
TS = int(RECEIVED.timestamp())


def hexmac(secret: str, message: bytes) -> str:
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def test_github_valid_wrong_secret_missing_and_tampered():
    headers = [["x-hub-signature-256", "sha256=" + hexmac(SECRET, BODY)]]
    assert verify("github", SECRET, headers, BODY, RECEIVED).valid
    assert not verify("github", "other", headers, BODY, RECEIVED).valid
    assert not verify("github", SECRET, headers, BODY + b" ", RECEIVED).valid
    missing = verify("github", SECRET, [], BODY, RECEIVED)
    assert not missing.valid and "X-Hub-Signature-256" in missing.reason
    assert missing.header == "X-Hub-Signature-256"


def test_stripe_checks_any_v1_and_measures_age_at_receipt():
    sig = hexmac(SECRET, f"{TS - 10}.".encode() + BODY)
    headers = [["stripe-signature", f"t={TS - 10},v1=deadbeef,v1={sig},v0=old"]]
    result = verify("stripe", SECRET, headers, BODY, RECEIVED)
    assert result.valid and result.age_seconds == 10
    assert not verify("stripe", "other", headers, BODY, RECEIVED).valid


def test_stripe_stale_timestamp_fails_even_with_a_matching_signature():
    old = TS - 301
    headers = [["stripe-signature", f"t={old},v1={hexmac(SECRET, f'{old}.'.encode() + BODY)}"]]
    result = verify("stripe", SECRET, headers, BODY, RECEIVED)
    assert not result.valid
    assert result.age_seconds == 301
    assert "300" in result.reason


def test_stripe_malformed_header():
    result = verify("stripe", SECRET, [["stripe-signature", "garbage"]], BODY, RECEIVED)
    assert not result.valid and "Malformed" in result.reason


def test_slack_v0_signature_with_timestamp():
    base = f"v0:{TS - 5}:".encode() + BODY
    headers = [
        ["x-slack-signature", "v0=" + hexmac(SECRET, base)],
        ["x-slack-request-timestamp", str(TS - 5)],
    ]
    assert verify("slack", SECRET, headers, BODY, RECEIVED).valid
    stale = [headers[0], ["x-slack-request-timestamp", str(TS - 5)]]
    assert not verify("slack", SECRET, stale, BODY, datetime.fromtimestamp(TS + 400, UTC)).valid
    assert not verify("slack", SECRET, headers[:1], BODY, RECEIVED).valid


def test_shopify_base64_hmac():
    digest = base64.b64encode(hmac.new(SECRET.encode(), BODY, hashlib.sha256).digest()).decode()
    headers = [["x-shopify-hmac-sha256", digest]]
    assert verify("shopify", SECRET, headers, BODY, RECEIVED).valid
    assert not verify("shopify", "nope", headers, BODY, RECEIVED).valid


async def test_verify_route_checks_a_captured_github_delivery(client):
    hook = await new_hook(client)
    sig = "sha256=" + hexmac(SECRET, BODY)
    rid = (
        await client.post(f"/h/{hook['id']}", content=BODY, headers={"X-Hub-Signature-256": sig})
    ).json()["id"]
    url = f"/api/hooks/{hook['id']}/requests/{rid}/verify"
    ok = await client.post(url, json={"provider": "github", "secret": SECRET}, headers=auth(hook))
    assert ok.status_code == 200 and ok.json()["valid"] is True
    bad = await client.post(url, json={"provider": "github", "secret": "x"}, headers=auth(hook))
    assert bad.json()["valid"] is False
    unknown = await client.post(url, json={"provider": "paypal", "secret": "x"}, headers=auth(hook))
    assert unknown.status_code == 422
    assert (await client.post(url, json={"provider": "github", "secret": "x"})).status_code == 401
