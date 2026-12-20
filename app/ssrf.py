"""SSRF guard for replays: only public internet addresses, checked after DNS resolution.

The caller connects to the exact IP returned here (see replay.py), so a DNS answer that
changes between the check and the connection (DNS rebinding) cannot redirect the request.
"""

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

Resolver = Callable[[str, int], Awaitable[list[str]]]

_NAT64 = ipaddress.ip_network("64:ff9b::/96")
_DEFAULT_PORTS = {"http": 80, "https": 443}
_RESOLVE_TIMEOUT_S = 3.0


class BlockedTarget(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Target:
    scheme: str
    host: str
    port: int
    ip: str
    path: str
    query: str

    @property
    def default_port(self) -> bool:
        return _DEFAULT_PORTS[self.scheme] == self.port


async def system_resolver(host: str, port: int) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(info[4][0]) for info in infos]


def is_public(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return is_public(ip.ipv4_mapped)
        if ip in _NAT64:  # NAT64 can translate to an internal IPv4 address
            return is_public(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
    return ip.is_global and not ip.is_multicast


async def check_target(url: str, resolver: Resolver = system_resolver) -> Target:
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    if scheme not in _DEFAULT_PORTS:
        raise BlockedTarget("Only http and https URLs can be replayed to")
    if parts.username is not None or parts.password is not None:
        raise BlockedTarget("URLs with credentials are not allowed")
    host = parts.hostname
    if not host:
        raise BlockedTarget("The URL has no host")
    try:
        port = parts.port or _DEFAULT_PORTS[scheme]
    except ValueError as exc:
        raise BlockedTarget("Invalid port") from exc

    try:
        addresses = [str(ipaddress.ip_address(host))]
    except ValueError:
        try:
            addresses = await asyncio.wait_for(resolver(host, port), _RESOLVE_TIMEOUT_S)
        except (OSError, TimeoutError) as exc:
            raise BlockedTarget(f"Could not resolve {host}") from exc
    if not addresses:
        raise BlockedTarget(f"Could not resolve {host}")

    for address in addresses:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
        if not is_public(ip):
            raise BlockedTarget(f"{host} resolves to {ip}, a private or reserved address")

    return Target(
        scheme=scheme,
        host=host,
        port=port,
        ip=str(ipaddress.ip_address(addresses[0].split("%", 1)[0])),
        path=parts.path or "/",
        query=parts.query,
    )
