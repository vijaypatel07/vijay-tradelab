"""Authentication, Supabase JWT, and multi-user local account session resolution."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import httpx
import jwt
from fastapi import Depends, HTTPException, Request, status

from app.core.config import Settings, get_settings

DEFAULT_DEV_USER_ID = "00000000-0000-0000-0000-000000000001"
_PLACEHOLDER_SUPABASE_URL = "https://your-project-ref.supabase.co"
_LOCAL_JWT_ISSUER = "nse-quantlab-local"
_PBKDF2_ITERATIONS = 200_000

_SECRET_LOCK = threading.Lock()
_IN_MEMORY_SECRETS: dict[str, str] = {}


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
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=ttl_days)).timestamp()),
    }
    return jwt.encode(payload, _get_local_auth_secret(settings, repo=repo), algorithm="HS256")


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

    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.get(
                f"{supabase_url}/auth/v1/user",
                headers={"Authorization": f"Bearer {token}"},
            )
        if resp.status_code != 200:
            raise _unauthorized("Invalid or expired Supabase Bearer token.")
        data = resp.json()
    except HTTPException:
        raise
    except Exception as exc:
        raise _unauthorized(f"Unable to verify Supabase token: {exc}") from exc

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
    raw_email = payload.get("email")
    raw_username = payload.get("username")
    return AuthenticatedUser(
        id=subject,
        email=str(raw_email).strip() if raw_email else None,
        username=str(raw_username).strip() if raw_username else None,
        auth_mode="LOCAL_MULTIUSER_JWT",
    )


def verify_supabase_jwt(
    token: str, settings: Settings, repo: Any = None
) -> AuthenticatedUser:
    """Verify a Supabase HS256 JWT token (or built-in TradeLab multi-user token)."""
    secret = settings.supabase_jwt_secret.strip()
    if not secret:
        if is_local_multiuser_enabled(settings):
            # Inspect issuer unverified strictly to route between TradeLab session JWT and Supabase userinfo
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
        payload = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            options={"verify_aud": False},
        )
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
        return AuthenticatedUser(
            id=dev_user_id,
            email="sandbox@quantlab.local",
            username="sandbox",
            auth_mode="LOCAL_DEV",
        )

    raise _unauthorized("Missing Authorization Bearer token.")
