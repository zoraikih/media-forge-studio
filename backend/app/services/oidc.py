"""OIDC / JWT bearer authentication (O5).

The verifier validates a bearer JWT against the issuer's JWKS: signature,
issuer, audience, expiry (required claims: ``exp``, ``iat``, ``sub``). Only
configured algorithms are accepted; ``none`` is never accepted.

What this does NOT do: no local user row is created, no roles are stored, no
refresh tokens are handled. A valid OIDC token is a stateless principal whose
role is derived from the configured roles claim on every request.
"""

from __future__ import annotations

import logging
import threading
from typing import Any

import httpx
import jwt

from ..core.config import Settings
from ..core.errors import AppError, unauthorized
from ..core.security import AuthContext

log = logging.getLogger("mediaforge.oidc")


class OIDCError(Exception):
    """Raised for configuration or verification failures (never 500s)."""


class OIDCVerifier:
    """Verify bearer JWTs against a JWKS endpoint."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._lock = threading.Lock()
        self._jwks_url: str | None = settings.oidc_jwks_url
        self._client: jwt.PyJWKClient | None = None
        self._client_cache_seconds = max(60, int(settings.oidc_cache_seconds))

    def jwks_url(self) -> str:
        """Configured JWKS URL, discovered from the issuer when not set."""
        if self._jwks_url:
            return self._jwks_url
        issuer = (self.settings.oidc_issuer or "").rstrip("/")
        if not issuer:
            raise OIDCError("OIDC issuer is not configured")
        try:
            with httpx.Client(timeout=10.0) as client:
                response = client.get(f"{issuer}/.well-known/openid-configuration")
                response.raise_for_status()
                jwks_uri = response.json().get("jwks_uri")
        except Exception as exc:  # noqa: BLE001 - configuration/network, not auth
            raise OIDCError(f"OIDC discovery failed: {exc}") from exc
        if not jwks_uri:
            raise OIDCError("OIDC discovery document has no jwks_uri")
        self._jwks_url = str(jwks_uri)
        return self._jwks_url

    def _get_client(self) -> jwt.PyJWKClient:
        with self._lock:
            if self._client is None:
                self._client = jwt.PyJWKClient(
                    self.jwks_url(),
                    cache_keys=True,
                    lifespan=self._client_cache_seconds,
                    timeout=10,
                )
            return self._client

    def _reset_client(self) -> None:
        """Drop the cached JWKS so a rotated key is fetched on the next call."""
        with self._lock:
            self._client = None

    def verify(self, token: str) -> AuthContext:
        settings = self.settings
        algorithms = settings.oidc_algorithm_list or ["RS256"]
        if "none" in [a.lower() for a in algorithms]:
            raise unauthorized("Algorithm 'none' is never accepted")

        try:
            client = self._get_client()
            try:
                key = client.get_signing_key_from_jwt(token)
            except jwt.PyJWKClientError:
                # Unknown kid: the IdP may have rotated keys. Refetch once.
                self._reset_client()
                client = self._get_client()
                key = client.get_signing_key_from_jwt(token)

            claims: dict[str, Any] = jwt.decode(
                token,
                key.key,
                algorithms=algorithms,
                audience=settings.oidc_audience or None,
                issuer=settings.oidc_issuer or None,
                options={
                    "require": ["exp", "iat", "sub"],
                    "verify_exp": True,
                    "verify_iat": True,
                    "verify_aud": bool(settings.oidc_audience),
                    "verify_iss": bool(settings.oidc_issuer),
                },
            )
        except AppError:
            raise
        except Exception as exc:  # noqa: BLE001 - every JWT failure is a 401
            log.info("OIDC token rejected: %s: %s", type(exc).__name__, exc)
            raise unauthorized("Invalid or expired OIDC token") from exc

        subject = str(
            claims.get(settings.oidc_username_claim) or claims.get("sub") or "oidc-user"
        )
        raw_roles = claims.get(settings.oidc_roles_claim) or []
        if isinstance(raw_roles, str):
            raw_roles = [part.strip() for part in raw_roles.split(",") if part.strip()]
        roles = {str(role) for role in raw_roles}
        role = "admin" if roles & settings.oidc_admin_role_list else "user"
        return AuthContext(mode="oidc", subject=subject, user_id=None, role=role)


_VERIFIERS: dict[int, OIDCVerifier] = {}
_VERIFIER_LOCK = threading.Lock()


def get_oidc_verifier(settings: Settings) -> OIDCVerifier:
    """One verifier per settings object (cached JWKS, thread-safe)."""
    key = id(settings)
    with _VERIFIER_LOCK:
        verifier = _VERIFIERS.get(key)
        if verifier is None:
            verifier = OIDCVerifier(settings)
            _VERIFIERS[key] = verifier
        return verifier


def reset_oidc_verifiers() -> None:
    """Test helper: drop cached verifiers (and their JWKS)."""
    with _VERIFIER_LOCK:
        _VERIFIERS.clear()


__all__ = ["OIDCError", "OIDCVerifier", "get_oidc_verifier", "reset_oidc_verifiers"]
