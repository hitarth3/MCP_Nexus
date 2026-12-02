import secrets
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.security import generate_api_secret, hash_api_secret
from app.db.base import find_many, find_one, insert_doc
from app.db.session import MongoDatabase, get_db
from app.models.identity import ApiClient, Membership, Organization, Role, User, Workspace
from app.repositories.workspace_repo import WorkspaceRepository
from app.schemas.auth import ApiClientCreate, ApiClientOut, UserOut, WorkspaceOut
from app.security.rbac import Principal, require_permission

router = APIRouter(tags=["Users & Workspaces"])


@router.get("/users", response_model=list[UserOut])
async def list_workspace_users(
    principal: Annotated[Principal, Depends(require_permission("settings:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> list[UserOut]:
    ws_uuid = uuid.UUID(principal.workspace_id)
    ws = await find_one(db, Workspace, {"id": ws_uuid})
    if ws is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    org = await find_one(db, Organization, {"id": ws.organization_id})
    if org is None:
        raise HTTPException(status_code=404, detail="Organization not found")

    memberships = await find_many(db, Membership, {"workspace_id": ws_uuid})
    if not memberships:
        return []
    users_by_id = {u.id: u for u in await find_many(db, User, {"id": {"$in": [str(m.user_id) for m in memberships]}})}
    roles_by_id = {r.id: r for r in await find_many(db, Role, {"id": {"$in": [str(m.role_id) for m in memberships]}})}

    result: list[UserOut] = []
    for m in memberships:
        u = users_by_id.get(m.user_id)
        r = roles_by_id.get(m.role_id)
        if u is None or r is None:
            continue
        result.append(
            UserOut(
                id=str(u.id),
                email=u.email,
                name=u.name,
                role=r.name,  # type: ignore[arg-type]
                department=u.department,
                organization=org.name,
                organizationId=str(org.id),
                workspace=ws.name,
                workspaceId=str(ws.id),
                mfaEnabled=u.mfa_enabled,
                lastLoginAt=u.last_login_at,
            )
        )
    return result


@router.get("/workspaces", response_model=list[WorkspaceOut])
async def list_my_workspaces(
    principal: Annotated[Principal, Depends(require_permission("servers:read"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> list[WorkspaceOut]:
    if principal.auth_type == "api_client":
        ws = await find_one(db, Workspace, {"id": uuid.UUID(principal.workspace_id)})
        if ws is None:
            return []
        return [
            WorkspaceOut(
                id=str(ws.id),
                organizationId=str(ws.organization_id),
                name=ws.name,
                slug=ws.slug,
                environment=ws.environment,
            )
        ]

    memberships = await find_many(db, Membership, {"user_id": uuid.UUID(principal.user_id)})
    ws_ids = [str(m.workspace_id) for m in memberships]
    rows = await find_many(db, Workspace, {"id": {"$in": ws_ids}}) if ws_ids else []
    return [
        WorkspaceOut(
            id=str(ws.id),
            organizationId=str(ws.organization_id),
            name=ws.name,
            slug=ws.slug,
            environment=ws.environment,
        )
        for ws in rows
    ]


@router.post("/api-clients", response_model=ApiClientOut, status_code=status.HTTP_201_CREATED)
async def create_api_client(
    payload: ApiClientCreate,
    principal: Annotated[Principal, Depends(require_permission("settings:write"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> ApiClientOut:
    ws_uuid = uuid.UUID(principal.workspace_id)
    client_id = f"nx_cli_{secrets.token_hex(4)}"
    raw_secret = generate_api_secret()
    record = ApiClient(
        workspace_id=ws_uuid,
        name=payload.name,
        client_id=client_id,
        secret_hash=hash_api_secret(raw_secret),
        scopes=payload.scopes,
        role_name=payload.roleName,
        status="active",
    )
    await insert_doc(db, record)
    repo = WorkspaceRepository(db, ws_uuid)
    await repo.record_audit(
        actor=principal.name,
        actor_role=principal.role,
        action="api_client.created",
        resource_type="settings",
        resource_name=client_id,
        ip_address=principal.client_ip,
    )
    return ApiClientOut(
        id=str(record.id),
        name=record.name,
        clientId=record.client_id,
        scopes=list(record.scopes),
        roleName=record.role_name,  # type: ignore[arg-type]
        lastUsed="Never",
        status=record.status,
        rawSecretOnce=raw_secret,
    )
