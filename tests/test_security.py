import re

from starlette.requests import Request

from app.security import (
    client_ip,
    filter_headers,
    hash_ip,
    hash_token,
    new_hook_id,
    new_token,
    token_matches,
)


def make_request(headers: list[tuple[bytes, bytes]], client: str = "198.51.100.4") -> Request:
    return Request({"type": "http", "headers": headers, "client": (client, 1234)})


def test_hook_id_is_12_lowercase_alphanumerics_and_unique():
    ids = {new_hook_id() for _ in range(500)}
    assert len(ids) == 500
    assert all(re.fullmatch(r"[a-z0-9]{12}", i) for i in ids)


def test_token_is_long_and_only_its_hash_is_kept():
    token = new_token()
    assert len(token) >= 43
    stored = hash_token(token)
    assert re.fullmatch(r"[0-9a-f]{64}", stored)
    assert token not in stored
    assert token_matches(token, stored)
    assert not token_matches(new_token(), stored)
    assert not token_matches("", stored)


def test_ip_hash_is_keyed():
    assert hash_ip("203.0.113.7", "k1") == hash_ip("203.0.113.7", "k1")
    assert hash_ip("203.0.113.7", "k1") != hash_ip("203.0.113.7", "k2")
    assert "203.0.113.7" not in hash_ip("203.0.113.7", "k1")


def test_client_ip_uses_socket_unless_proxy_is_trusted():
    request = make_request([(b"x-forwarded-for", b"1.2.3.4, 10.0.0.1")])
    assert client_ip(request, trust_proxy=False) == "198.51.100.4"
    assert client_ip(request, trust_proxy=True) == "1.2.3.4"
    real = make_request([(b"x-real-ip", b"5.6.7.8"), (b"x-forwarded-for", b"1.2.3.4")])
    assert client_ip(real, trust_proxy=True) == "5.6.7.8"


def test_filter_headers_strips_platform_headers_and_keeps_duplicates_in_order():
    raw = [
        (b"host", b"hooklens.vercel.app"),
        (b"x-test", b"one"),
        (b"x-vercel-oidc-token", b"eyJsecret"),
        (b"x-vercel-id", b"bom1::abc"),
        (b"x-forwarded-for", b"1.2.3.4"),
        (b"x-real-ip", b"1.2.3.4"),
        (b"forwarded", b"for=1.2.3.4"),
        (b"x-matched-path", b"/h/abc"),
        (b"X-Test", b"two"),
        (b"user-agent", b"GitHub-Hookshot/abc"),
    ]
    assert filter_headers(raw) == [
        ["host", "hooklens.vercel.app"],
        ["x-test", "one"],
        ["x-test", "two"],
        ["user-agent", "GitHub-Hookshot/abc"],
    ]
