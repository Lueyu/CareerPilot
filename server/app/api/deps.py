"""Authenticated principals (HttpOnly Cookie session + PAT) and workspace isolation."""
from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session
from app.models import Workspace
from app.models.auth import AuthAccount
from app.services.local_credentials import AuthenticatedPrincipal, authenticate, tenant_workspace_ids

try:
    from app.services.auth_accounts import authenticate_cookie_session
    from app.services.auth_security import UNSAFE_METHODS, read_session_cookie, verify_csrf_origin
except ModuleNotFoundError:  # minimal public-only image omits personal cookie auth
    authenticate_cookie_session = None  # type: ignore[assignment]
    UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
    read_session_cookie = None  # type: ignore[assignment]
    verify_csrf_origin = None  # type: ignore[assignment]


async def require_auth(
    request: Request = None,
    authorization: str | None = Header(default=None),
    x_api_token: str | None = Header(default=None),
) -> AuthenticatedPrincipal:
    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    elif x_api_token:
        token = x_api_token

    if token:
        return await authenticate(token)

    if (
        read_session_cookie is not None
        and verify_csrf_origin is not None
        and authenticate_cookie_session is not None
        and isinstance(request, Request)
        and read_session_cookie(request)
    ):
        verify_csrf_origin(request)
        principal = await authenticate_cookie_session(request)
        if principal is not None:
            return principal
        raise HTTPException(status_code=401, detail="登录会话已失效，请重新登录。")

    return await authenticate(None)


async def require_local_owner(scope: AuthenticatedPrincipal = Depends(require_auth)) -> None:
    if not scope.is_owner:
        raise HTTPException(status_code=403, detail="local owner required")


def _non_owner_account_workspace_ids():
    return select(AuthAccount.workspace_id).where(AuthAccount.is_owner.is_(False))


async def get_workspace(
    request: Request = None,
    session: AsyncSession = Depends(get_session),
    _auth: AuthenticatedPrincipal = Depends(require_auth),
    x_workspace: str | None = Header(default=None),
) -> Workspace:
    statement = select(Workspace)
    if _auth.is_owner:
        slug = x_workspace or get_settings().default_workspace_slug
        statement = statement.where(
            Workspace.slug == slug,
            Workspace.id.not_in(tenant_workspace_ids()),
            Workspace.id.not_in(_non_owner_account_workspace_ids()),
        )
    else:
        if x_workspace == "demo":
            if isinstance(request, Request) and request.method.upper() in UNSAFE_METHODS:
                raise HTTPException(status_code=403, detail="演示工作区仅支持只读浏览。")
            statement = statement.where(Workspace.slug == "demo", Workspace.is_demo.is_(True))
        else:
            statement = statement.where(Workspace.id == _auth.workspace_id)
            if x_workspace:
                statement = statement.where(Workspace.slug == x_workspace)
    ws = (await session.execute(statement)).scalar_one_or_none()
    if ws is None:
        raise HTTPException(status_code=404, detail="workspace not found")
    return ws


async def require_developer_workspace(
    ws: Workspace = Depends(get_workspace),
    _auth: AuthenticatedPrincipal = Depends(require_auth),
) -> Workspace:
    if not _auth.can_view_developer_diagnostics(ws.id):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "DEVELOPER_TIER_REQUIRED",
                "message": "该工程诊断能力仅对已通过签发令牌认证的开发者账号开放。",
            },
        )
    return ws
