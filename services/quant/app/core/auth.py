"""Authentication, Supabase JWT, and multi-user local account session resolution."""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import secrets
import threading
import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import httpx
import jwt
from fastapi import Depends, HTTPException, Request, status

from app.core.config import Settings, get_settings

DEFAULT_DEV_USER_ID = "00000000-0000-4000-8000-000000000001"
_PLACEHOLDER_SUPABASE_URL = "https://your-project-ref.supabase.co"
_LOCAL_JWT_ISSUER = "nse-quantlab-local"
_LOCAL_RESET_PURPOSE = "password_reset"
_PBKDF2_ITERATIONS = 200_000

_logger = logging.getLogger("tradelab.auth")
_SECRET_LOCK = threading.Lock()
_IN_MEMORY_SECRETS: dict[str, str] = {}
_JWKS_LOCK = threading.Lock()
_JWKS_CLIENTS: dict[str, jwt.PyJWKClient] = {}

_SECRET_URL_RE = re.compile(
    r"((?:apikey|api_key|key|token|secret|password)=)([^&\s'\"]+)",
    re.IGNORECASE,
)


def redact_secrets(text: str) -> str:
    """Strip sensitive query/secret parameters from error text or logs."""
    if not text:
        return ""
    return _SECRET_URL_RE.sub(r"\1[REDACTED]", str(text))


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding window rate limiter for auth & heavy endpoints."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, bucket: str, limit: int, window_seconds: int = 60) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            q = self._hits[bucket]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= limit:
                retry_after = max(1, int(window_seconds - (now - q[0])))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Too many requests. Retry after {retry_after}s.",
                    headers={"Retry-After": str(retry_after)},
                )
            q.append(now)


rate_limiter = SlidingWindowRateLimiter()


def get_client_ip(request: Request) -> str:
    """Extract client IP safely honoring forwarded headers when behind proxy."""
    fwd = request.headers.get("x-forwarded-for", "").strip()
    if fwd:
        first = fwd.split(",")[0].strip()
        if first:
            return first
    if request.client and request.client.host:
        return str(request.client.host)
    return "unknown"


def _is_valid_uuid_str(val: str) -> bool:
    try:
        uuid.UUID(str(val))
        return True
    except (ValueError, AttributeError, TypeError):
        return False


@dataclass(frozen=True, slots=True)
class AuthenticatedUser:
    """Verified user identity derived from Supabase JWT, local account JWT, or dev sandbox."""

    id: str
    email: Optional[str] = None
    username: Optional[str] = None
    auth_mode: str = "SUPABASE_JWT"


def is_local_multiuser_enabled(settings: Settings) -> bool:
    """Return True when built-in PBKDF2 accounts are permitted (SQLite or cloud Postgres)."""
    if settings.supabase_jwt_secret.strip():
        return False
    if settings.is_production:
        return bool(settings.app_auth_secret.strip())
    if settings.database_url.strip():
        return True
    return settings.allow_local_dev_store


def describe_auth_mode(settings: Settings) -> str:
    """Return active authentication posture label for health diagnostics."""
    if settings.supabase_jwt_secret.strip():
        return "SUPABASE_JWT"
    if is_local_multiuser_enabled(settings):
        return "ACCOUNT_JWT" if settings.database_url.strip() else "LOCAL_MULTIUSER"
    if settings.is_production:
        return "SUPABASE_JWT"
    return "JWT_REQUIRED"


def hash_password(password: str) -> str:
    """Hash a plaintext password using PBKDF2-HMAC-SHA256 with a 16-byte random salt."""
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        _PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against a stored PBKDF2-HMAC-SHA256 hash in constant time."""
    try:
        algo, iter_str, salt_hex, digest_hex = stored_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except (ValueError, TypeError):
        return False

    actual = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        iterations,
    )
    return hmac.compare_digest(actual, expected)


def _get_local_auth_secret(settings: Settings, repo: Any = None) -> str:
    """Resolve persistent HMAC signing key from env, DB app_meta, or local dev storage."""
    env_secret = settings.app_auth_secret.strip()
    if env_secret:
        return env_secret

    if repo is not None and hasattr(repo, "get_or_create_auth_secret"):
        return str(repo.get_or_create_auth_secret())

    sqlite_path = settings.resolved_sqlite_path
    with _SECRET_LOCK:
        if sqlite_path == ":memory:":
            if sqlite_path not in _IN_MEMORY_SECRETS:
                _IN_MEMORY_SECRETS[sqlite_path] = secrets.token_hex(32)
            return _IN_MEMORY_SECRETS[sqlite_path]

        secret_file = Path(sqlite_path).parent / ".local_auth_secret"
        if secret_file.exists():
            cached = secret_file.read_text(encoding="utf-8").strip()
            if len(cached) >= 32:
                return cached

        secret_file.parent.mkdir(parents=True, exist_ok=True)
        generated = secrets.token_hex(32)
        secret_file.write_text(generated, encoding="utf-8")
        return generated


def issue_local_account_jwt(
    *,
    user_id: str,
    username: str,
    display_name: str,
    email: Optional[str],
    settings: Settings,
    repo: Any = None,
    ttl_days: int = 14,
    token_version: int = 0,
) -> str:
    """Issue a signed HS256 session token for a dedicated TradeLab user account."""
    if not is_local_multiuser_enabled(settings):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Built-in account issuance is disabled when Supabase JWT / strict production mode is active.",
        )
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "aud": "authenticated",
        "iss": _LOCAL_JWT_ISSUER,
        "username": username,
        "display_name": display_name,
        "email": email,
        "ver": int(token_version),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=ttl_days)).timestamp()),
    }
    return jwt.encode(payload, _get_local_auth_secret(settings, repo=repo), algorithm="HS256")


def issue_password_reset_token(
    *,
    user_id: str,
    password_hash: str,
    settings: Settings,
    repo: Any = None,
    ttl_minutes: int = 15,
) -> str:
    """Issue a single-use short-lived reset token bound to current password hash."""
    if not is_local_multiuser_enabled(settings):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Local password reset is disabled when Supabase Auth is active.",
        )
    now = datetime.now(timezone.utc)
    pwd_fp = hashlib.sha256(password_hash.encode("utf-8")).hexdigest()[:16]
    payload = {
        "sub": user_id,
        "aud": "authenticated",
        "iss": _LOCAL_JWT_ISSUER,
        "purpose": _LOCAL_RESET_PURPOSE,
        "fp": pwd_fp,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=ttl_minutes)).timestamp()),
    }
    return jwt.encode(payload, _get_local_auth_secret(settings, repo=repo), algorithm="HS256")


def verify_password_reset_token(
    *,
    token: str,
    settings: Settings,
    repo: Any,
) -> dict[str, Any]:
    """Verify short-lived reset token and ensure password fingerprint still matches."""
    try:
        payload = jwt.decode(
            token,
            _get_local_auth_secret(settings, repo=repo),
            algorithms=["HS256"],
            issuer=_LOCAL_JWT_ISSUER,
            options={"verify_aud": False},
        )
    except jwt.ExpiredSignatureError as exc:
        raise _unauthorized("Password reset token has expired. Request a new one.") from exc
    except jwt.InvalidTokenError as exc:
        raise _unauthorized("Invalid password reset token.") from exc

    if payload.get("purpose") != _LOCAL_RESET_PURPOSE:
        raise _unauthorized("Invalid password reset token purpose.")
    subject = str(payload.get("sub") or "").strip()
    fp = str(payload.get("fp") or "")
    if not subject or not fp:
        raise _unauthorized("Malformed reset token.")

    acct = repo.get_local_account_credentials(subject)
    if acct is None:
        raise _unauthorized("Account not found for reset token.")
    current_fp = hashlib.sha256(str(acct["password_hash"]).encode("utf-8")).hexdigest()[:16]
    if not hmac.compare_digest(fp, current_fp):
        raise _unauthorized("Reset token has already been used or invalidated.")
    return acct


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _validate_audience_if_present(payload: dict[str, Any]) -> None:
    """Validate Supabase 'authenticated' audience claim safely when present."""
    aud = payload.get("aud")
    if aud is None:
        return
    if isinstance(aud, str):
        if aud != "authenticated":
            raise _unauthorized("Invalid JWT audience claim.")
        return
    if isinstance(aud, list):
        if "authenticated" not in aud:
            raise _unauthorized("Invalid JWT audience claim.")
        return
    raise _unauthorized("Invalid JWT audience claim.")


def _verify_via_supabase_userinfo(token: str, settings: Settings) -> AuthenticatedUser:
    """Fallback verification via Supabase /auth/v1/user when secret is omitted in dev."""
    supabase_url = settings.supabase_url.strip().rstrip("/")
    if not supabase_url or supabase_url == _PLACEHOLDER_SUPABASE_URL:
        raise _unauthorized("Bearer authentication is not configured.")

    headers: dict[str, str] = {"Authorization": f"Bearer {token}"}
    anon_key = settings.supabase_anon_key.strip()
    if anon_key:
        headers["apikey"] = anon_key

    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.get(
                f"{supabase_url}/auth/v1/user",
                headers=headers,
            )
        if resp.status_code != 200:
            raise _unauthorized("Invalid or expired Supabase Bearer token.")
        data = resp.json()
    except HTTPException:
        raise
    except Exception as exc:
        _logger.warning("Supabase userinfo lookup failed: %s", redact_secrets(str(exc)))
        raise _unauthorized("Unable to verify Supabase authentication token.") from exc

    user_id = str(data.get("id") or "").strip()
    if not user_id:
        raise _unauthorized("Verified Supabase user payload missing id.")
    email = data.get("email")
    return AuthenticatedUser(
        id=user_id,
        email=str(email) if email else None,
        auth_mode="SUPABASE_JWT",
    )


def _verify_local_account_jwt(
    token: str, settings: Settings, repo: Any = None
) -> AuthenticatedUser:
    """Verify a built-in TradeLab multi-user session JWT."""
    try:
        payload = jwt.decode(
            token,
            _get_local_auth_secret(settings, repo=repo),
            algorithms=["HS256"],
            issuer=_LOCAL_JWT_ISSUER,
            options={"verify_aud": False},
        )
    except jwt.ExpiredSignatureError as exc:
        raise _unauthorized("Session has expired. Please sign in again.") from exc
    except jwt.InvalidTokenError as exc:
        raise _unauthorized("Invalid session token.") from exc

    _validate_audience_if_present(payload)
    subject = str(payload.get("sub") or "").strip()
    if not subject:
        raise _unauthorized("Session token missing subject claim.")

    # Verify account exists and token_version matches (revokes stale tokens on password reset/change)
    if repo is not None and hasattr(repo, "get_local_account_credentials"):
        acct = repo.get_local_account_credentials(subject)
        if acct is None:
            raise _unauthorized("Session account no longer exists. Please sign in again.")
        token_ver = payload.get("ver")
        db_ver = int(acct.get("token_version") or 0)
        if token_ver is not None and int(token_ver) != db_ver:
            raise _unauthorized("Session invalidated after password update. Please sign in again.")

    raw_email = payload.get("email")
    raw_username = payload.get("username")
    return AuthenticatedUser(
        id=subject,
        email=str(raw_email).strip() if raw_email else None,
        username=str(raw_username).strip() if raw_username else None,
        auth_mode="LOCAL_MULTIUSER_JWT",
    )


def _get_supabase_jwks_client(supabase_url: str) -> jwt.PyJWKClient:
    jwks_url = f"{supabase_url}/auth/v1/.well-known/jwks.json"
    with _JWKS_LOCK:
        client = _JWKS_CLIENTS.get(jwks_url)
        if client is None:
            client = jwt.PyJWKClient(jwks_url, cache_keys=True)
            _JWKS_CLIENTS[jwks_url] = client
        return client


def verify_supabase_jwt(
    token: str, settings: Settings, repo: Any = None
) -> AuthenticatedUser:
    """Verify a Supabase HS256/RS256/ES256 JWT token (or built-in TradeLab multi-user token)."""
    secret = settings.supabase_jwt_secret.strip()
    try:
        header = jwt.get_unverified_header(token)
        alg = str(header.get("alg") or "HS256").upper()
    except jwt.InvalidTokenError:
        alg = "HS256"

    if not secret:
        if is_local_multiuser_enabled(settings):
            try:
                unverified = jwt.decode(
                    token,
                    options={"verify_signature": False, "verify_exp": False},
                )
            except jwt.InvalidTokenError:
                unverified = {}
            if isinstance(unverified, dict) and unverified.get("iss") == _LOCAL_JWT_ISSUER:
                return _verify_local_account_jwt(token, settings, repo=repo)
            supabase_url = settings.supabase_url.strip().rstrip("/")
            if not supabase_url or supabase_url == _PLACEHOLDER_SUPABASE_URL:
                return _verify_local_account_jwt(token, settings, repo=repo)
        return _verify_via_supabase_userinfo(token, settings)

    try:
        if alg in ("RS256", "ES256"):
            supabase_url = settings.supabase_url.strip().rstrip("/")
            if not supabase_url or supabase_url == _PLACEHOLDER_SUPABASE_URL:
                raise _unauthorized("Asymmetric Supabase JWKS verification requires SUPABASE_URL.")
            jwks_client = _get_supabase_jwks_client(supabase_url)
            signing_key = jwks_client.get_signing_key_from_jwt(token)
            payload = jwt.decode(
                token,
                signing_key.key,
                algorithms=[alg],
                options={"verify_aud": False},
            )
        else:
            payload = jwt.decode(
                token,
                secret,
                algorithms=["HS256"],
                options={"verify_aud": False},
            )
    except HTTPException:
        raise
    except jwt.ExpiredSignatureError as exc:
        raise _unauthorized("Bearer token has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise _unauthorized("Invalid Bearer authentication token.") from exc

    if not isinstance(payload, dict):
        raise _unauthorized("Malformed JWT payload.")

    _validate_audience_if_present(payload)

    subject = str(payload.get("sub") or "").strip()
    if not subject:
        raise _unauthorized("JWT token missing subject ('sub') claim.")

    raw_email = payload.get("email")
    email = str(raw_email).strip() if raw_email else None
    return AuthenticatedUser(
        id=subject,
        email=email or None,
        auth_mode="SUPABASE_JWT",
    )


def get_current_user(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> AuthenticatedUser:
    """Resolve authenticated user strictly from verified JWT or explicit dev sandbox."""
    repo = getattr(getattr(request.app, "state", None), "repo", None)
    auth_header = request.headers.get("Authorization")
    if auth_header is not None:
        cleaned = auth_header.strip()
        parts = cleaned.split(None, 1)
        if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
            raise _unauthorized("Authorization header must use 'Bearer <token>' format.")
        return verify_supabase_jwt(parts[1].strip(), settings, repo=repo)

    if (
        not settings.is_production
        and settings.allow_local_dev_store
        and not settings.supabase_jwt_secret.strip()
    ):
        dev_user_id = (request.headers.get("X-Dev-User-Id") or "").strip()
        if not dev_user_id:
            dev_user_id = DEFAULT_DEV_USER_ID
        if len(dev_user_id) > 128:
            raise _unauthorized("X-Dev-User-Id exceeds maximum allowed length.")
        if not _is_valid_uuid_str(dev_user_id):
            raise _unauthorized("X-Dev-User-Id must be a valid UUID.")
        return AuthenticatedUser(
            id=str(uuid.UUID(dev_user_id)),
            email="sandbox@quantlab.local",
            username="sandbox",
            auth_mode="LOCAL_DEV",
        )

    raise _unauthorized("Missing Authorization Bearer token.")
