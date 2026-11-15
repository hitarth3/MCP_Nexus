import base64
import hashlib
import json
import secrets
import time
from typing import Any

import httpx
import jwt
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings, get_settings


def _normalize_fernet_key(raw_key: str) -> bytes:
    raw = raw_key.encode("utf-8")
    try:
        decoded = base64.urlsafe_b64decode(raw)
        if len(decoded) == 32:
            return raw
    except Exception:
        pass
    digest = hashlib.sha256(raw).digest()
    return base64.urlsafe_b64encode(digest)


def encrypt_secret(plaintext: str, settings: Settings | None = None) -> str:
    cfg = settings or get_settings()
    fernet = Fernet(_normalize_fernet_key(cfg.credential_encryption_key))
    return fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str, settings: Settings | None = None) -> str:
    cfg = settings or get_settings()
    fernet = Fernet(_normalize_fernet_key(cfg.credential_encryption_key))
    try:
        return fernet.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt stored credential") from exc


def mask_secret_preview(value: str | None) -> str:
    if not value:
        return "••••••••"
    if value.startswith(("vault://", "env:", "${")):
        return value
    if len(value) <= 6:
        return "••••••••"
    return f"{value[:3]}••••••{value[-3:]}"


def canonical_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def hash_api_secret(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def generate_api_secret() -> str:
    return f"nx_sec_{secrets.token_urlsafe(32)}"


class JWKSCache:
    def __init__(self) -> None:
        self._keys: dict[str, Any] = {}
        self._fetched_at: float = 0.0

    async def get_signing_key(self, kid: str | None, settings: Settings) -> Any:
        now = time.monotonic()
        if not self._keys or (now - self._fetched_at) > settings.keycloak_jwks_cache_ttl_seconds:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(settings.keycloak_jwks_url)
                resp.raise_for_status()
                jwks = resp.json()
                self._keys = {
                    k["kid"]: jwt.algorithms.RSAAlgorithm.from_jwk(json.dumps(k))
                    for k in jwks.get("keys", [])
                    if k.get("kid")
                }
                self._fetched_at = now
        if kid and kid in self._keys:
            return self._keys[kid]
        if len(self._keys) == 1:
            return next(iter(self._keys.values()))
        raise ValueError("Signing key not found in Keycloak JWKS")


jwks_cache = JWKSCache()


def create_dev_access_token(
    *,
    subject: str,
    email: str,
    name: str,
    role: str,
    organization_id: str,
    workspace_id: str,
    scopes: list[str] | None = None,
    settings: Settings | None = None,
    expires_in_seconds: int = 28_800,
) -> str:
    cfg = settings or get_settings()
    if cfg.app_env == "production" or not cfg.enable_dev_auth:
        raise RuntimeError("Dev token issuance is disabled outside explicit development mode")
    now = int(time.time())
    payload = {
        "sub": subject,
        "email": email,
        "name": name,
        "iss": "mcp-nexus-dev",
        "aud": cfg.keycloak_audience,
        "iat": now,
        "exp": now + expires_in_seconds,
        "realm_access": {"roles": [role]},
        "scope": " ".join(scopes or ["openid", "profile", "email", "mcp:nexus"]),
        "org_id": organization_id,
        "workspace_id": workspace_id,
        "token_mode": "dev_auth",
    }
    return jwt.encode(payload, cfg.dev_jwt_secret, algorithm="HS256")


def _oauth_signing_secret(settings: Settings | None = None) -> str:
    cfg = settings or get_settings()
    return hashlib.sha256(f"mcp-nexus-oauth:{cfg.credential_encryption_key}".encode()).hexdigest()


def create_oauth_access_token(
    *,
    subject: str,
    email: str,
    name: str,
    role: str,
    organization_id: str,
    workspace_id: str,
    scopes: list[str] | None = None,
    settings: Settings | None = None,
    expires_in_seconds: int = 28_800,
) -> str:
    cfg = settings or get_settings()
    now = int(time.time())
    payload = {
        "sub": subject,
        "email": email,
        "name": name,
        "iss": "mcp-nexus-oauth",
        "aud": cfg.keycloak_audience,
        "iat": now,
        "exp": now + expires_in_seconds,
        "realm_access": {"roles": [role]},
        "scope": " ".join(scopes or ["openid", "profile", "email", "mcp:nexus"]),
        "org_id": organization_id,
        "workspace_id": workspace_id,
        "token_mode": "google_oauth",
    }
    return jwt.encode(payload, _oauth_signing_secret(cfg), algorithm="HS256")


def sign_oauth_state(payload: dict[str, Any], settings: Settings | None = None, ttl_seconds: int = 900) -> str:
    cfg = settings or get_settings()
    now = int(time.time())
    claims = {
        **payload,
        "iss": "mcp-nexus-oauth-state",
        "iat": now,
        "exp": now + ttl_seconds,
        "nonce": secrets.token_urlsafe(12),
    }
    return jwt.encode(claims, _oauth_signing_secret(cfg), algorithm="HS256")


def verify_oauth_state(state: str, settings: Settings | None = None) -> dict[str, Any]:
    cfg = settings or get_settings()
    claims = jwt.decode(
        state,
        _oauth_signing_secret(cfg),
        algorithms=["HS256"],
        issuer="mcp-nexus-oauth-state",
        options={"require": ["exp", "iat", "iss"]},
    )
    return dict(claims)


async def verify_bearer_token(token: str, settings: Settings | None = None) -> dict[str, Any]:
    cfg = settings or get_settings()
    unverified_header = jwt.get_unverified_header(token)
    alg = unverified_header.get("alg", "RS256")

    if alg == "HS256":
        unverified_claims = jwt.decode(token, options={"verify_signature": False})
        if unverified_claims.get("iss") == "mcp-nexus-oauth":
            claims = jwt.decode(
                token,
                _oauth_signing_secret(cfg),
                algorithms=["HS256"],
                audience=cfg.keycloak_audience,
                issuer="mcp-nexus-oauth",
                options={"require": ["exp", "iat", "sub", "aud", "iss"]},
            )
            return dict(claims)

        if cfg.app_env == "production" or not cfg.enable_dev_auth:
            raise jwt.InvalidTokenError("HS256 dev tokens are not accepted in this environment")
        claims = jwt.decode(
            token,
            cfg.dev_jwt_secret,
            algorithms=["HS256"],
            audience=cfg.keycloak_audience,
            issuer="mcp-nexus-dev",
            options={"require": ["exp", "iat", "sub", "aud", "iss"]},
        )
        return dict(claims)

    signing_key = await jwks_cache.get_signing_key(unverified_header.get("kid"), cfg)
    claims = jwt.decode(
        token,
        signing_key,
        algorithms=["RS256", "ES256"],
        audience=cfg.keycloak_audience,
        issuer=cfg.keycloak_issuer,
        options={"require": ["exp", "iat", "sub", "aud", "iss"]},
    )
    return dict(claims)
