#!/usr/bin/env python3
"""Shared allowlist and shape validation for WEEX API base URLs."""

from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import urlparse


FUTURES_DEMO_API_ORIGIN = "https://api-sim.weex.com"
FUTURES_DEMO_API_ORIGINS = frozenset({FUTURES_DEMO_API_ORIGIN, "https://stg-api-sim.weex.tech"})
ALLOWED_WEEX_BASE_DOMAINS = ("weex.com", "weex.tech")
REDACTED_WEEX_AUTH_HEADER_NAMES = frozenset(
    {
        "ACCESS-KEY",
        "ACCESS-PASSPHRASE",
        "ACCESS-SIGN",
    }
)


class BaseUrlPolicyError(ValueError):
    """Raised when a configured WEEX base URL violates the local safety policy."""

    def __init__(self, reason_key: str, *, label: str, host: str | None = None) -> None:
        self.reason_key = reason_key
        self.label = label
        self.host = host
        super().__init__(self.localized_message("en"))

    def localized_message(self, language: str) -> str:
        resolved_language = "zh" if language == "zh" else "en"
        messages = {
            "en": {
                "empty": "{label} cannot be empty.",
                "shape": "{label} must be a full https URL.",
                "userinfo": "{label} must not include username or password components.",
                "query_fragment": "{label} must not include query or fragment components.",
                "path_prefix": "{label} must be the full HTTPS origin without a path prefix. Verify the intended host before saving.",
                "demo_origin": "{label} must use https://api-sim.weex.com or https://stg-api-sim.weex.tech.",
                "host": "{label} must use a weex.com or weex.tech host; got {host!r}.",
            },
            "zh": {
                "empty": "{label} 不能为空。",
                "shape": "{label} 必须是完整的 https:// URL。",
                "userinfo": "{label} 不能包含用户名或密码。",
                "query_fragment": "{label} 不能包含查询参数或 fragment。",
                "path_prefix": "{label} 必须填写完整的 HTTPS 源地址，不能包含路径前缀。请核实主机地址后再保存。",
                "demo_origin": "{label} 只能填写 https://api-sim.weex.com 或 https://stg-api-sim.weex.tech。",
                "host": "{label} 必须使用 weex.com 或 weex.tech 及其子域名；当前域名为 {host!r}。",
            },
        }
        template = messages[resolved_language][self.reason_key]
        return template.format(label=self.label, host=self.host)


def _canonical_hostname(hostname: str) -> str:
    value = hostname.strip().rstrip(".").lower()
    try:
        return value.encode("idna").decode("ascii")
    except UnicodeError:
        return value


def is_allowed_weex_hostname(hostname: str) -> bool:
    canonical = _canonical_hostname(hostname)
    return any(canonical == domain or canonical.endswith(f".{domain}") for domain in ALLOWED_WEEX_BASE_DOMAINS)


def _url_hostname(raw_url: str) -> str:
    if not isinstance(raw_url, str):
        return ""
    try:
        hostname = urlparse(raw_url).hostname
    except ValueError:
        return ""
    return _canonical_hostname(hostname) if hostname else ""


def uses_futures_demo_hostname(raw_url: str) -> bool:
    return _url_hostname(raw_url) in {urlparse(value).hostname for value in FUTURES_DEMO_API_ORIGINS}


def uses_futures_production_hostname(raw_url: str) -> bool:
    return _url_hostname(raw_url) == "api-contract.weex.com"


def validate_weex_base_url(
    raw_url: str, *, label: str = "base URL", normalize_default_port: bool = False, require_origin_only: bool = False
) -> str:
    value = str(raw_url or "").strip()
    if not value:
        raise BaseUrlPolicyError("empty", label=label)

    try:
        parsed = urlparse(value)
        port = parsed.port
    except ValueError as exc:
        raise BaseUrlPolicyError("shape", label=label) from exc
    if parsed.scheme != "https" or not parsed.netloc or not parsed.hostname:
        raise BaseUrlPolicyError("shape", label=label)
    if port is not None and port < 1:
        raise BaseUrlPolicyError("shape", label=label)
    if parsed.username or parsed.password:
        raise BaseUrlPolicyError("userinfo", label=label)
    if parsed.query or parsed.fragment:
        raise BaseUrlPolicyError("query_fragment", label=label)
    if not is_allowed_weex_hostname(parsed.hostname):
        raise BaseUrlPolicyError("host", label=label, host=parsed.hostname)
    if require_origin_only and (parsed.path not in {"", "/"} or parsed.params):
        raise BaseUrlPolicyError("path_prefix", label=label)

    if normalize_default_port and parsed.netloc.endswith(":443"):
        value = parsed._replace(netloc=parsed.netloc.removesuffix(":443")).geturl()
    return value.rstrip("/")


def validate_futures_demo_base_url(raw_url: str, *, label: str = "demo base URL") -> str:
    origin = validate_weex_base_url(raw_url, label=label, normalize_default_port=True, require_origin_only=True)
    if origin not in FUTURES_DEMO_API_ORIGINS:
        raise BaseUrlPolicyError("demo_origin", label=label)
    return origin


def resolve_futures_demo_base_url(profile: object | None) -> str:
    """Resolve the selected profile's demo origin, including legacy demo-only profiles."""
    if isinstance(profile, Mapping):
        configured = profile.get("demo_base_url")
        legacy_contract = profile.get("contract_base_url")
    else:
        configured = getattr(profile, "demo_base_url", None)
        legacy_contract = getattr(profile, "contract_base_url", None)
    if configured is None and uses_futures_demo_hostname(legacy_contract):
        return validate_futures_demo_base_url(legacy_contract)
    if not configured:
        return FUTURES_DEMO_API_ORIGIN
    return validate_futures_demo_base_url(configured)
