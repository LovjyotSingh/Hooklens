import pytest

from app.ssrf import BlockedTarget, check_target


def resolver_for(mapping: dict[str, list[str]]):
    async def resolve(host: str, port: int) -> list[str]:
        if host not in mapping:
            raise OSError("no such host")
        return mapping[host]

    return resolve


PUBLIC = resolver_for(
    {"api.example.com": ["93.184.215.14"], "v6.example.com": ["2606:2800:21f:cb07::1"]}
)


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://127.1/",
        "http://10.0.0.5/hook",
        "http://172.16.0.1/",
        "http://192.168.1.1/",
        "http://100.64.0.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://0.0.0.0/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://[::ffff:a9fe:a9fe]/",
        "http://[64:ff9b::a00:1]/",
        "http://[fe80::1]/",
        "http://[fd00::1]/",
        "http://224.0.0.1/",
        "http://255.255.255.255/",
        "http://2130706433/",
    ],
)
async def test_private_and_reserved_addresses_are_blocked(url):
    with pytest.raises(BlockedTarget):
        await check_target(url, PUBLIC)


async def test_hostnames_resolving_to_private_addresses_are_blocked():
    resolver = resolver_for(
        {"localhost": ["127.0.0.1"], "sneaky.example": ["93.184.215.14", "10.0.0.1"]}
    )
    with pytest.raises(BlockedTarget, match="private or reserved"):
        await check_target("http://localhost:8000/", resolver)
    # Every DNS answer must be public, or a rebinding attacker picks the private one.
    with pytest.raises(BlockedTarget):
        await check_target("https://sneaky.example/", resolver)


@pytest.mark.parametrize(
    ("url", "reason"),
    [
        ("ftp://api.example.com/", "http and https"),
        ("file:///etc/passwd", "http and https"),
        ("http://user:pw@api.example.com/", "credentials"),
        ("http:///nohost", "host"),
        ("http://api.example.com:99999/", "port"),
        ("http://unknown.example/", "resolve"),
    ],
)
async def test_bad_urls_are_blocked_with_a_reason(url, reason):
    with pytest.raises(BlockedTarget, match=reason):
        await check_target(url, PUBLIC)


async def test_public_hosts_are_allowed_and_pinned_to_the_checked_ip():
    target = await check_target("https://api.example.com/hooks/in?x=1", PUBLIC)
    assert (target.scheme, target.host, target.port, target.ip) == (
        "https",
        "api.example.com",
        443,
        "93.184.215.14",
    )
    assert (target.path, target.query) == ("/hooks/in", "x=1")
    v6 = await check_target("http://v6.example.com:8080", PUBLIC)
    assert (v6.ip, v6.port, v6.path) == ("2606:2800:21f:cb07::1", 8080, "/")
    literal = await check_target("http://93.184.215.14/", PUBLIC)
    assert literal.ip == "93.184.215.14"
