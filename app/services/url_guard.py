"""限制服务端代发请求的目标地址，避免用户配置把进程变成内网代理。"""

from __future__ import annotations

import ipaddress
import os
import socket
from urllib.parse import urlparse


class UnsafeUrlError(ValueError):
    """目标地址不允许由服务端访问。"""


def private_urls_allowed() -> bool:
    """自托管用户若要把 Webhook 或模型指到局域网，设置 ALLOW_PRIVATE_URLS=true。"""
    return os.getenv("ALLOW_PRIVATE_URLS", "").strip().lower() in {"1", "true", "yes", "on"}


def _is_blocked(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return any((
        ip.is_private,
        ip.is_loopback,
        ip.is_link_local,
        ip.is_reserved,
        ip.is_multicast,
        ip.is_unspecified,
    ))


def validate_public_http_url(
    url: str,
    *,
    allow_private: bool | None = None,
    require_resolvable: bool = True,
) -> str:
    """只接受 http/https，并拒绝本机、内网、链路本地或云元数据地址。

    require_resolvable=False 时只做字面量与主机名黑名单校验（适合保存配置）；
    真正发起请求前应再以默认参数校验，防止 DNS 重绑定。
    """
    if not isinstance(url, str) or not url.strip():
        raise UnsafeUrlError("地址不能为空")
    value = url.strip()
    parsed = urlparse(value)
    host = parsed.hostname
    if parsed.scheme not in {"http", "https"} or not host:
        raise UnsafeUrlError("仅允许 http 或 https 地址")

    allow = private_urls_allowed() if allow_private is None else allow_private
    if allow:
        return value

    lowered = host.lower().rstrip(".")
    if lowered in {"localhost", "metadata.google.internal"} or lowered.endswith(".localhost"):
        raise UnsafeUrlError("不允许访问本机或元数据地址")

    literal_ip = None
    try:
        literal_ip = ipaddress.ip_address(lowered)
    except ValueError:
        literal_ip = None

    if literal_ip is not None:
        if _is_blocked(literal_ip):
            raise UnsafeUrlError("不允许访问内网或本机地址")
        return value

    if not require_resolvable:
        return value

    try:
        infos = socket.getaddrinfo(lowered, None)
    except socket.gaierror as exc:
        raise UnsafeUrlError("无法解析目标地址") from exc

    addresses = []
    for info in infos:
        try:
            addresses.append(ipaddress.ip_address(info[4][0]))
        except ValueError:
            continue
    if not addresses:
        raise UnsafeUrlError("无法解析目标地址")
    for ip in addresses:
        if _is_blocked(ip):
            raise UnsafeUrlError("不允许访问内网或本机地址")
    return value
