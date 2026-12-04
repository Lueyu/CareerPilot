"""统一认证与密钥存储底座：账号注册与认领、Cookie 会话、密码恢复、OAuth2+PKCE、本地 PAT 与密文存储。

依赖边界：仅向下依赖 `app.platform.workspace`、`app.platform.runtime`、`app.models` 与 `app.config`。
"""
from app.platform.auth.developer_tokens import (
    issue_developer_token,
    list_developer_tokens,
    revoke_developer_token,
    verify_and_bind_developer_token,
)
from app.platform.auth.recovery import change_account_password, recover_account_password
from app.platform.auth.registration import (
    AccountPayload,
    claim_owner_with_api_token,
    has_any_registered_account,
    register_account,
)
from app.platform.auth.sessions import (
    authenticate_cookie_session,
    issue_browser_session,
    list_account_identities,
    login_with_password,
    login_with_pat,
)

__all__ = [
    "AccountPayload",
    "authenticate_cookie_session",
    "change_account_password",
    "claim_owner_with_api_token",
    "developer_tokens",
    "has_any_registered_account",
    "issue_browser_session",
    "issue_developer_token",
    "list_account_identities",
    "list_developer_tokens",
    "local_credentials",
    "login_with_password",
    "login_with_pat",
    "oauth",
    "recover_account_password",
    "recovery",
    "register_account",
    "registration",
    "revoke_developer_token",
    "secret_storage",
    "security",
    "sessions",
    "verify_and_bind_developer_token",
]
