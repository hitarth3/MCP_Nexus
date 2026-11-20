import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Header, HTTPException, Request, status

from app.core.config import get_settings
from app.core.security import hash_api_secret, verify_bearer_token
from app.db.base import find_one
from app.db.session import MongoDatabase, get_db
from app.models.identity import ApiClient, Membership, Role, User, Workspace

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "administrator": {
        "servers:read",
        "servers:write",
        "servers:delete",
        "tools:read",
        "tools:execute_read",
        "tools:execute_write",
        "resources:read",
        "prompts:read",
        "workflows:read",
        "workflows:write",
        "approvals:read",
        "approvals:decide",
        "security:read",
        "security:write",
        "analytics:read",
        "audit:read",
        "settings:read",
        "settings:write",
    },
    "developer": {
        "servers:read",
        "tools:read",
        "tools:execute_read",
        "tools:execute_write",
        "resources:read",
        "prompts:read",
        "workflows:read",
        "workflows:write",
        "approvals:read",
        "security:read",
        "analytics:read",
        "audit:read",
        "settings:read",
    },
    "operator": {
        "servers:read",
        "servers:write",
        "tools:read",
        "tools:execute_read",
        "resources:read",
        "prompts:read",
        "workflows:read",
        "approvals:read",
        "approvals:decide",
        "security:read",
        "analytics:read",
        "audit:read",
        "settings:read",
    },
    "viewer": {
        "servers:read",
        "tools:read",
        "resources:read",
        "prompts:read",
        "workflows:read",
        "approvals:read",
        "security:read",
        "analytics:read",
        "audit:read",
        "settings:read",
    },
}


@dataclass
class Principal:
    user_id: str
    email: str
    name: str
    role: str
    organization_id: str
    workspace_id: str
    permissions: set[str]
    auth_type: str  # oidc_jwt | dev_jwt | api_client
    client_ip: str = "0.0.0.0"


def _extract_role_from_claims(claims: dict[str, Any]) -> str:
    realm_roles = claims.get("realm_access", {}).get("roles", [])
    for candidate in ("administrator", "operator", "developer", "viewer"):
        if candidate in realm_roles:
            return candidate
    return "viewer"


async def resolve_principal_from_token(
    token: str,
    db: MongoDatabase,
    requested_workspace_id: str | None = None,
    client_ip: str = "0.0.0.0",
) -> Principal:
    try:
        claims = await verify_bearer_token(token, get_settings())
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired authentication token: {exc}",
        ) from exc

    sub = str(claims.get("sub", ""))
    email = str(claims.get("email", ""))
    token_role = _extract_role_from_claims(claims)

    user = await find_one(db, User, {"$or": [{"external_sub": sub}, {"email": email}]})
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authenticated user not found or inactive")

    mem_filter: dict[str, Any] = {"user_id": user.id}
    if requested_workspace_id:
        try:
            ws_uuid = uuid.UUID(requested_workspace_id)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid workspace ID") from exc
        mem_filter["workspace_id"] = ws_uuid

    membership = await find_one(db, Membership, mem_filter)
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User does not belong to the requested workspace",
        )

    role = await find_one(db, Role, {"id": membership.role_id})
    role_name = role.name if role is not None else token_role
    effective_role = role_name if role_name in ROLE_PERMISSIONS else token_role
    return Principal(
        user_id=str(user.id),
        email=user.email,
        name=user.name,
        role=effective_role,
        organization_id=str(membership.organization_id),
        workspace_id=str(membership.workspace_id),
        permissions=ROLE_PERMISSIONS.get(effective_role, ROLE_PERMISSIONS["viewer"]),
        auth_type="dev_jwt" if claims.get("token_mode") == "dev_auth" else "oidc_jwt",
        client_ip=client_ip,
    )


async def get_current_principal(
    request: Request,
    db: Annotated[MongoDatabase, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
    x_workspace_id: Annotated[str | None, Header(alias="X-Workspace-ID")] = None,
    x_client_id: Annotated[str | None, Header(alias="X-Client-ID")] = None,
    x_client_secret: Annotated[str | None, Header(alias="X-Client-Secret")] = None,
) -> Principal:
    client_ip = request.client.host if request.client else "0.0.0.0"

    if authorization and authorization.lower().startswith("bearer "):
        raw_token = authorization.split(" ", 1)[1].strip()
        return await resolve_principal_from_token(raw_token, db, x_workspace_id, client_ip)

    if x_client_id and x_client_secret:
        client = await find_one(db, ApiClient, {"client_id": x_client_id, "status": "active"})
        if client is None or client.secret_hash != hash_api_secret(x_client_secret):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid service API client credentials")
        ws = await find_one(db, Workspace, {"id": client.workspace_id})
        if ws is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Workspace not found for API client")
        if x_workspace_id and x_workspace_id != str(ws.id):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="API client not authorized for workspace")
        role_perms = ROLE_PERMISSIONS.get(client.role_name, ROLE_PERMISSIONS["viewer"])
        allowed_perms = role_perms & set(client.scopes) if client.scopes else role_perms
        return Principal(
            user_id=str(client.id),
            email=f"{client.client_id}@service.mcpnexus.local",
            name=client.name,
            role=client.role_name,
            organization_id=str(ws.organization_id),
            workspace_id=str(ws.id),
            permissions=allowed_perms,
            auth_type="api_client",
            client_ip=client_ip,
        )

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing authentication credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )


def require_permission(permission: str) -> Callable[..., Awaitable[Principal]]:
    async def _dependency(principal: Annotated[Principal, Depends(get_current_principal)]) -> Principal:
        if permission not in principal.permissions:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{principal.role}' lacks required permission '{permission}'",
            )
        return principal

    return _dependency


async def get_optional_principal(
    request: Request,
    db: Annotated[MongoDatabase, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
    x_workspace_id: Annotated[str | None, Header(alias="X-Workspace-ID")] = None,
) -> Principal | None:
    if authorization and authorization.lower().startswith("bearer "):
        raw_token = authorization.split(" ", 1)[1].strip()
        try:
            client_ip = request.client.host if request.client else "0.0.0.0"
            return await resolve_principal_from_token(raw_token, db, x_workspace_id, client_ip)
        except HTTPException:
            return None
    return None
