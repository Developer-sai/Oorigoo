"""Simple JWT auth. No new native dependencies: password hashing is stdlib
(hashlib.pbkdf2_hmac), tokens are pyjwt (pure Python, MIT licensed).

Every request checks the token's embedded `token_version` against the
user's current value in the database (one indexed SQLite read). This means
a password change, role change, or account deactivation invalidates every
outstanding token immediately -- see company.bump_token_version(). It costs
a DB read per request instead of a purely stateless JWT; at this app's
scale (one company, SQLite) that's negligible and worth the immediacy.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.core import config

_security = HTTPBearer(auto_error=False)

_PBKDF2_ITERATIONS = 260_000


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), _PBKDF2_ITERATIONS)
    return f"{salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, digest_hex = stored.split("$", 1)
    except ValueError:
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), _PBKDF2_ITERATIONS)
    return hmac.compare_digest(candidate.hex(), digest_hex)


class CurrentUser(BaseModel):
    id: str
    org_id: str
    email: str
    full_name: str
    role: str
    team_id: str | None = None
    token_version: int = 0


def create_access_token(user: CurrentUser) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user.id,
        "org_id": user.org_id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "team_id": user.team_id,
        "token_version": user.token_version,
        "iat": now,
        "exp": now + timedelta(hours=config.JWT_EXPIRY_HOURS),
    }
    return jwt.encode(payload, config.JWT_SECRET, algorithm=config.JWT_ALGORITHM)


def _decode_token(token: str) -> CurrentUser:
    try:
        payload = jwt.decode(token, config.JWT_SECRET, algorithms=[config.JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired, please log in again")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid authentication token")

    return CurrentUser(
        id=payload["sub"],
        org_id=payload["org_id"],
        email=payload["email"],
        full_name=payload["full_name"],
        role=payload["role"],
        team_id=payload.get("team_id"),
        token_version=payload.get("token_version", 0),
    )


def verify_token(token: str) -> CurrentUser | None:
    """Decode + validate a token, including the token_version revocation
    check. Returns None instead of raising on any failure -- used where an
    HTTPException isn't appropriate, e.g. the WebSocket handshake."""
    try:
        user = _decode_token(token)
    except HTTPException:
        return None

    # Deferred import: app.services.company imports hash_password from this
    # module, so importing it at module load time here would be circular.
    from app.services import company

    current_version = company.get_token_version(user.id)
    if current_version is None or current_version != user.token_version:
        return None
    return user


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_security),
) -> CurrentUser:
    if not credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    user = verify_token(credentials.credentials)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session, please log in again",
        )
    return user


async def require_admin(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    return user


async def require_manager_or_admin(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    if user.role not in ("admin", "manager"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Manager or admin access required")
    return user


# --------------------------------------------------------------------------
# Login brute-force protection. In-memory, per-process -- consistent with
# the rest of this app's single-worker deployment (see README). Keyed by
# the *attempted* email, not IP, so it can't be bypassed by rotating source
# IPs the way the global rate limiter's per-IP window can be.
# --------------------------------------------------------------------------

_failed_attempts: dict[str, list[float]] = defaultdict(list)


def register_failed_login(email: str) -> None:
    now = time.monotonic()
    attempts = _failed_attempts[email.lower().strip()]
    attempts.append(now)
    cutoff = now - config.LOGIN_LOCKOUT_SECONDS
    _failed_attempts[email.lower().strip()] = [t for t in attempts if t > cutoff]


def clear_failed_logins(email: str) -> None:
    _failed_attempts.pop(email.lower().strip(), None)


def assert_not_locked_out(email: str) -> None:
    now = time.monotonic()
    cutoff = now - config.LOGIN_LOCKOUT_SECONDS
    attempts = [t for t in _failed_attempts.get(email.lower().strip(), []) if t > cutoff]
    if len(attempts) >= config.MAX_LOGIN_ATTEMPTS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many failed login attempts. Try again in {config.LOGIN_LOCKOUT_SECONDS} seconds.",
        )
