"""Settings read from the environment, checked once at start.

A setting that is wrong stops the start with a `ConfigError` that names the variable. It is never
replaced by a default: a typo in PG_NO_AUTH or PG_DETECTOR would otherwise change what the gateway
protects without anyone noticing. Error messages name the variable and the accepted values, never
the value of a key or the contents of a key file.

    from privacy_gateway.config import GatewayConfig

    gw = GatewayConfig.from_env().create()      # the Gateway the service would build

Variables read here
    PG_DETECTOR         hybrid (default) or rules
    PG_CHECKER          true or false: the optional local checker LLM
    PG_HOLD_PROFILE     letters or chat
    PG_DEFAULT_LANG     en, hi, hi-Latn, de, fr or es: skip the language guess
    PG_ALLOW_VALUES     comma-separated literal values that are never masked (your own company name)

The vault's variables (PG_VAULT_PATH, PG_VAULT_KEY, PG_VAULT_KEY_FILE, PG_VAULT_TTL_SECONDS,
PG_VAULT_MAX_ENTRIES and their older VAULT_ names) are read by the vault itself when the Gateway is
built (privacy_gateway/engine/vault.py), and the model pack's by the model loader
(privacy_gateway/engine/model.py), so there is one place that knows each of them. `create()` reports
a wrong vault setting as a `ConfigError` too. Set `model_pack`, `vault_path`, `vault_key` or
`vault_ttl` on a `GatewayConfig` in code to override the environment.

The HTTP service's own settings (keys, upstream, limits) are in privacy_gateway/server.py and use
the helpers below.
"""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from privacy_gateway.errors import PrivacyGatewayError

if TYPE_CHECKING:
    from privacy_gateway.gateway import Gateway

__all__ = ["ConfigError", "GatewayConfig"]

DETECTORS = ("hybrid", "rules")
HOLD_PROFILES = ("letters", "chat")
LANGS = ("en", "hi", "hi-Latn", "de", "fr", "es")
_TRUE = ("true", "1", "yes")
_FALSE = ("false", "0", "no")


# Address ranges that stay inside an organisation's own network (RFC 1918, RFC 6598, RFC 4193).
_PRIVATE_NETWORKS = tuple(
    ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "fc00::/7")
)


class ConfigError(RuntimeError, PrivacyGatewayError):
    """The gateway or the service will not start with these settings."""


# ---------------------------------------------------------------- reading one variable
def env_str(name: str) -> str | None:
    """The variable without surrounding spaces, or None when it is unset or empty."""
    return os.environ.get(name, "").strip() or None


def parse_bool(name: str, raw: str) -> bool:
    value = raw.strip().lower()
    if value in _TRUE:
        return True
    if value in _FALSE:
        return False
    raise ConfigError(f"{name} must be true or false (also accepted: 1, 0, yes, no)")


def env_bool(name: str, default: bool = False) -> bool:
    raw = env_str(name)
    return default if raw is None else parse_bool(name, raw)


def env_choice(name: str, choices: tuple[str, ...], default: str | None = None) -> str | None:
    raw = env_str(name)
    if raw is None:
        return default
    if raw not in choices:
        raise ConfigError(f"{name} must be one of: {', '.join(choices)}")
    return raw


def env_number(name: str, default: float) -> float:
    raw = env_str(name)
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError:
        value = 0.0
    if not 0 < value < float("inf"):
        raise ConfigError(f"{name} must be a positive number")
    return value


def env_int(name: str, default: int | None) -> int | None:
    raw = env_str(name)
    if raw is None:
        return default
    if not (raw.isascii() and raw.isdigit()) or int(raw) < 1:
        raise ConfigError(f"{name} must be a whole number of 1 or more")
    return int(raw)


def env_list(name: str) -> tuple[str, ...]:
    """A comma-separated variable as a tuple, empty entries dropped."""
    return tuple(part.strip() for part in os.environ.get(name, "").split(",") if part.strip())


def env_file(name: str) -> str | None:
    """The text of the file a *_FILE variable points at (a mounted secret), or None when unset."""
    path = env_str(name)
    if path is None:
        return None
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as e:
        raise ConfigError(f"{name}: the file could not be read ({type(e).__name__})") from None


def env_url(name: str) -> str | None:
    """An http or https base URL without its trailing slash."""
    raw = env_str(name)
    if raw is None:
        return None
    try:
        parts = urlsplit(raw)
        scheme, host = parts.scheme, parts.hostname
        _ = parts.port  # a port that is not a number raises here
    except ValueError:
        scheme, host = "", None
    if scheme not in ("http", "https") or not host:
        raise ConfigError(f"{name} must be an http:// or https:// URL")
    return raw.rstrip("/")


def plaintext_public_host(url: str | None) -> str | None:
    """The host of an http:// URL that is not loopback or private, else None.

    Masked text is still customer text, so sending it unencrypted outside the machine or the private
    network deserves a warning at start. A name with no dot ("ollama", a compose or cluster service)
    is treated as private, because it cannot be a public name.
    """
    if not url:
        return None
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.scheme != "http" or not host:
        return None
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        local_name = "." not in host or host == "localhost" or host.endswith((".localhost", ".internal", ".local"))
        return None if local_name else host
    inside = address.is_loopback or address.is_link_local or any(address in net for net in _PRIVATE_NETWORKS)
    return None if inside else host


# ---------------------------------------------------------------- the Gateway's settings
@dataclass(frozen=True)
class GatewayConfig:
    """Everything a Gateway is built from. `None` and empty mean: leave the Gateway's default alone."""

    detector: str = "hybrid"
    model_pack: str | None = None
    checker: bool = False
    vault_path: str | None = None
    vault_key: str | None = field(default=None, repr=False)  # never printed
    vault_ttl: int | None = None
    hold_profile: str | None = None
    default_lang: str | None = None
    allow_values: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.detector not in DETECTORS:
            raise ConfigError("PG_DETECTOR must be one of: " + ", ".join(DETECTORS))
        if self.checker and self.detector != "hybrid":
            raise ConfigError("PG_CHECKER only applies to PG_DETECTOR=hybrid")
        if self.hold_profile is not None and self.hold_profile not in HOLD_PROFILES:
            raise ConfigError("PG_HOLD_PROFILE must be one of: " + ", ".join(HOLD_PROFILES))
        if self.default_lang is not None and self.default_lang not in LANGS:
            raise ConfigError("PG_DEFAULT_LANG must be one of: " + ", ".join(LANGS))
        if self.vault_path is not None and self.vault_key is None:
            raise ConfigError("vault_path needs vault_key: refusing to start with a throwaway key")
        if self.vault_key is not None:
            try:
                ok = len(bytes.fromhex(self.vault_key)) == 32
            except ValueError:
                ok = False
            if not ok:
                raise ConfigError("vault_key must be 64 hex characters (256 bits)")
        if self.vault_ttl is not None and self.vault_ttl < 1:
            raise ConfigError("vault_ttl must be a whole number of seconds, 1 or more")

    @classmethod
    def from_env(cls) -> GatewayConfig:
        detector = env_choice("PG_DETECTOR", DETECTORS, "hybrid")
        assert detector is not None
        return cls(
            detector=detector,
            checker=env_bool("PG_CHECKER"),
            hold_profile=env_choice("PG_HOLD_PROFILE", HOLD_PROFILES),
            default_lang=env_choice("PG_DEFAULT_LANG", LANGS),
            allow_values=env_list("PG_ALLOW_VALUES"),
        )

    def create(self, *, preload: bool = False) -> Gateway:
        """Build the Gateway. Only settings that differ from the Gateway's defaults are passed on.

        A setting the Gateway refuses (an unreadable vault file, a wrong key) raises `ConfigError`.
        A missing model pack still raises `ModelUnavailable`, which says how to install one.
        """
        from privacy_gateway.engine.vault import VaultConfigError
        from privacy_gateway.gateway import Gateway

        kwargs: dict[str, Any] = {}
        if self.model_pack is not None:
            kwargs["model_pack"] = self.model_pack
        if self.checker:
            kwargs["checker"] = True
        if self.vault_path is not None:
            kwargs["vault_path"] = self.vault_path
            kwargs["vault_key"] = self.vault_key
        if self.vault_ttl is not None:
            kwargs["vault_ttl"] = self.vault_ttl
        if self.hold_profile is not None:
            kwargs["hold_profile"] = self.hold_profile
        if self.default_lang is not None:
            kwargs["default_lang"] = self.default_lang
        if self.allow_values:
            # imported only when used, so a plain configuration does not depend on the policy module
            from privacy_gateway.policy import Policy

            kwargs["policy"] = Policy(allow=self.allow_values)
        if preload:
            kwargs["preload"] = True
        try:
            return Gateway(self.detector, **kwargs)
        except (VaultConfigError, ValueError, OSError) as e:
            # these messages come from our own checks and from the operating system: they name a
            # setting or a path, never request text
            raise ConfigError(f"the gateway could not start: {e}") from None
