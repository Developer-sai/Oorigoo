"""Authentication endpoints.

No public self-registration -- a company's internal tool shouldn't let
anyone sign themselves up. New accounts are created by an admin via
POST /api/auth/users; the first admin account comes from the seed script.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.core.auth import (
    CurrentUser,
    assert_not_locked_out,
    clear_failed_logins,
    create_access_token,
    get_current_user,
    register_failed_login,
    require_admin,
    verify_password,
)
from app.core.schemas import CreateUserRequest, LoginRequest, LoginResponse, User
from app.services import company

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=LoginResponse)
async def login(body: LoginRequest) -> LoginResponse:
    assert_not_locked_out(body.email)

    found = company.get_user_by_email(body.email)
    if not found:
        register_failed_login(body.email)
        raise HTTPException(status_code=401, detail="Invalid email or password")

    user, password_hash, token_version = found
    if not verify_password(body.password, password_hash):
        register_failed_login(body.email)
        raise HTTPException(status_code=401, detail="Invalid email or password")

    clear_failed_logins(body.email)
    token_user = CurrentUser(
        id=user.id, org_id=user.org_id, email=user.email, full_name=user.full_name,
        role=user.role.value, team_id=user.team_id, token_version=token_version,
    )
    token = create_access_token(token_user)
    return LoginResponse(access_token=token, user=user)


@router.get("/me", response_model=User)
async def me(current: CurrentUser = Depends(get_current_user)) -> User:
    return User(
        id=current.id, org_id=current.org_id, email=current.email,
        full_name=current.full_name, role=current.role, team_id=current.team_id,
    )


@router.post("/users", response_model=User)
async def create_user(body: CreateUserRequest, admin: CurrentUser = Depends(require_admin)) -> User:
    if company.get_user_by_email(body.email):
        raise HTTPException(status_code=409, detail="A user with this email already exists")
    return company.create_user(admin.org_id, body)


@router.get("/users", response_model=list[User])
async def list_users(admin: CurrentUser = Depends(require_admin)) -> list[User]:
    return company.list_users(admin.org_id)
