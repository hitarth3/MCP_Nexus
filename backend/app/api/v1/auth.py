import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, status

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.security import (
    create_dev_access_token,
    create_oauth_access_token,
    decrypt_secret,
    sign_oauth_state,
    verify_oauth_state,
)
from app.db.base import find_one
from app.db.session import MongoDatabase, get_db
from app.models.identity import Membership, Organization, Role, User, UserOAuthConnection, Workspace
from app.schemas.auth import (
    AtlassianAdminConfigOut,
    AtlassianAdminConfigUpdate,
    AtlassianConnectionStatusOut,
    AtlassianOAuthCallbackOut,
    AtlassianOAuthCallbackRequest,
    AtlassianOAuthStartOut,
    AtlassianOAuthStartRequest,
    AuthConfigOut,
    AuthSessionOut,
    DevTokenRequest,
    GoogleAdminConfigOut,
    GoogleAdminConfigUpdate,
    GoogleAvailableServicesOut,
    GoogleConnectionStatusOut,
    GoogleOAuthCallbackOut,
    GoogleOAuthCallbackRequest,
    GoogleOAuthServiceItemOut,
    GoogleOAuthStartOut,
    GoogleOAuthStartRequest,
    GoogleServerConnectionStateOut,
    PkceExchangeRequest,
    UserOut,
)
from app.security.rbac import (
    Principal,
    get_current_principal,
    get_optional_principal,
    require_permission,
    resolve_principal_from_token,
)
from app.services.atlassian_oauth import (
    build_atlassian_authorize_url,
    disconnect_user_atlassian,
    exchange_atlassian_code,
    fetch_atlassian_accessible_resources,
    fetch_jira_myself,
    get_atlassian_server_required_scopes,
    get_or_bootstrap_atlassian_client,
    list_atlassian_oauth_servers,
    mask_atlassian_client_config,
    upsert_atlassian_client_config,
    upsert_user_atlassian_connection,
)
from app.services.google_oauth import (
    build_google_authorize_url,
    disconnect_user_google,
    exchange_google_code,
    fetch_google_userinfo,
    get_or_bootstrap_google_client,
    get_server_required_scopes,
    list_google_oauth_servers,
    mask_google_client_config,
    parse_google_oauth_json,
    provision_or_login_google_user,
    resolve_default_workspace,
    upsert_google_client_config,
    upsert_user_google_connection,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.get("/config", response_model=AuthConfigOut)
async def get_auth_config() -> AuthConfigOut:
    cfg = get_settings()
    return AuthConfigOut(
        mode="dev_auth_enabled" if (cfg.enable_dev_auth and cfg.app_env != "production") else "keycloak_oidc",
        keycloakEnabled=True,
        devAuthEnabled=cfg.enable_dev_auth and cfg.app_env != "production",
        issuer=cfg.keycloak_issuer,
        authUrl=cfg.keycloak_auth_url,
        tokenUrl=cfg.keycloak_token_url,
        clientId=cfg.keycloak_client_id,
        audience=cfg.keycloak_audience,
    )


@router.post("/dev-token", response_model=AuthSessionOut)
async def issue_dev_token(
    payload: DevTokenRequest,
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> AuthSessionOut:
    cfg = get_settings()
    if cfg.app_env == "production" or not cfg.enable_dev_auth:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Development token issuance is disabled. Use Keycloak OIDC Authorization Code + PKCE.",
        )

    user = await find_one(db, User, {"email": str(payload.email)})
    membership: Membership | None = None
    role: Role | None = None

    if user is None:
        role = await find_one(db, Role, {"name": payload.role})
        if role is not None:
            membership = await find_one(db, Membership, {"role_id": role.id})
            if membership is not None:
                user = await find_one(db, User, {"id": membership.user_id})
        if user is None or membership is None or role is None:
            raise HTTPException(status_code=404, detail="No seeded user found for development login")
    else:
        membership = await find_one(db, Membership, {"user_id": user.id})
        if membership is None:
            raise HTTPException(status_code=403, detail="User has no workspace membership")
        role = await find_one(db, Role, {"id": membership.role_id})
        if role is None:
            raise HTTPException(status_code=403, detail="Assigned role not found")

    ws = await find_one(db, Workspace, {"id": membership.workspace_id})
    if ws is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    org = await find_one(db, Organization, {"id": ws.organization_id})
    if org is None:
        raise HTTPException(status_code=404, detail="Organization not found")

    token = create_dev_access_token(
        subject=user.external_sub,
        email=user.email,
        name=user.name,
        role=role.name,
        organization_id=str(org.id),
        workspace_id=str(ws.id),
        settings=cfg,
    )
    return AuthSessionOut(
        user=UserOut(
            id=str(user.id),
            email=user.email,
            name=user.name,
            role=role.name,  # type: ignore[arg-type]
            department=user.department,
            organization=org.name,
            organizationId=str(org.id),
            workspace=ws.name,
            workspaceId=str(ws.id),
            mfaEnabled=user.mfa_enabled,
            lastLoginAt=user.last_login_at,
        ),
        accessToken=token,
        expiresAt=datetime.now(UTC) + timedelta(hours=8),
        authMode="dev_auth",
    )


@router.post("/pkce/exchange", response_model=AuthSessionOut)
async def exchange_pkce_code(
    payload: PkceExchangeRequest,
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> AuthSessionOut:
    cfg = get_settings()
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(
            cfg.keycloak_token_url,
            data={
                "grant_type": "authorization_code",
                "client_id": cfg.keycloak_client_id,
                "code": payload.code,
                "code_verifier": payload.codeVerifier,
                "redirect_uri": payload.redirectUri,
            },
        )
        if resp.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Keycloak authorization code exchange failed",
            )
        token_data = resp.json()

    access_token = str(token_data["access_token"])
    principal = await resolve_principal_from_token(access_token, db)
    ws = await find_one(db, Workspace, {"id": uuid.UUID(principal.workspace_id)})
    org = await find_one(db, Organization, {"id": uuid.UUID(principal.organization_id)})
    if ws is None or org is None:
        raise HTTPException(status_code=404, detail="Workspace or organization not found")

    return AuthSessionOut(
        user=UserOut(
            id=principal.user_id,
            email=principal.email,
            name=principal.name,
            role=principal.role,  # type: ignore[arg-type]
            department="Platform",
            organization=org.name,
            organizationId=str(org.id),
            workspace=ws.name,
            workspaceId=str(ws.id),
            mfaEnabled=True,
            lastLoginAt=datetime.now(UTC),
        ),
        accessToken=access_token,
        expiresAt=datetime.now(UTC) + timedelta(seconds=int(token_data.get("expires_in", 3600))),
        authMode="keycloak_oidc",
    )


@router.get("/me", response_model=UserOut)
async def get_me(
    principal: Annotated[Principal, Depends(get_current_principal)],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> UserOut:
    ws = await find_one(db, Workspace, {"id": uuid.UUID(principal.workspace_id)})
    org = await find_one(db, Organization, {"id": uuid.UUID(principal.organization_id)})
    if ws is None or org is None:
        raise HTTPException(status_code=404, detail="Workspace or organization not found")
    user = await find_one(db, User, {"email": principal.email})
    return UserOut(
        id=principal.user_id,
        email=principal.email,
        name=principal.name,
        role=principal.role,  # type: ignore[arg-type]
        department=user.department if user else "Service Account",
        organization=org.name,
        organizationId=str(org.id),
        workspace=ws.name,
        workspaceId=str(ws.id),
        mfaEnabled=user.mfa_enabled if user else False,
        lastLoginAt=user.last_login_at if user else None,
    )


@router.get("/google/available-services", response_model=GoogleAvailableServicesOut)
async def get_google_available_services(
    db: Annotated[MongoDatabase, Depends(get_db)],
    workspaceId: str | None = None,
) -> GoogleAvailableServicesOut:
    cfg = get_settings()
    ws = await resolve_default_workspace(db, workspaceId)
    oauth_cfg = await get_or_bootstrap_google_client(db, ws.id, cfg)
    servers = await list_google_oauth_servers(db, ws.id)
    return GoogleAvailableServicesOut(
        configured=oauth_cfg is not None,
        redirectUri=oauth_cfg.redirect_uri if oauth_cfg else cfg.google_oauth_redirect_uri,
        services=[
            GoogleOAuthServiceItemOut(
                serverId=str(srv.id),
                name=srv.name,
                namespace=srv.namespace,
                description=srv.description,
                scopes=get_server_required_scopes(srv),
            )
            for srv in servers
        ],
    )


@router.post("/google/start", response_model=GoogleOAuthStartOut)
async def start_google_oauth(
    payload: GoogleOAuthStartRequest,
    db: Annotated[MongoDatabase, Depends(get_db)],
    principal: Annotated[Principal | None, Depends(get_optional_principal)] = None,
) -> GoogleOAuthStartOut:
    cfg = get_settings()
    ws = await resolve_default_workspace(db, principal.workspace_id if principal else payload.workspaceId)
    oauth_cfg = await get_or_bootstrap_google_client(db, ws.id, cfg)
    if oauth_cfg is None:
        raise AppError(
            "GOOGLE_OAUTH_NOT_CONFIGURED",
            "Administrator has not configured Google OAuth Client credentials yet.",
            status_code=412,
        )

    servers = await list_google_oauth_servers(db, ws.id)
    requested_ids = set(payload.serverIds) if payload.serverIds else None
    selected_servers = [s for s in servers if requested_ids is None or str(s.id) in requested_ids]

    scopes: list[str] = []
    for srv in selected_servers:
        for scope in get_server_required_scopes(srv):
            if scope not in scopes:
                scopes.append(scope)

    redirect_uri = (payload.redirectUri or oauth_cfg.redirect_uri or cfg.google_oauth_redirect_uri).strip()
    state = sign_oauth_state(
        {
            "workspace_id": str(ws.id),
            "server_ids": [str(s.id) for s in selected_servers],
            "user_id": principal.user_id if principal else None,
            "redirect_uri": redirect_uri,
        },
        cfg,
    )
    auth_url = build_google_authorize_url(
        client_id=oauth_cfg.client_id,
        redirect_uri=redirect_uri,
        scopes=scopes,
        state=state,
    )
    return GoogleOAuthStartOut(authUrl=auth_url, scopes=scopes, redirectUri=redirect_uri)


@router.post("/google/callback", response_model=GoogleOAuthCallbackOut)
async def complete_google_oauth(
    payload: GoogleOAuthCallbackRequest,
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> GoogleOAuthCallbackOut:
    cfg = get_settings()
    try:
        state_claims = verify_oauth_state(payload.state, cfg)
    except Exception as exc:
        raise AppError("INVALID_OAUTH_STATE", f"Invalid or expired Google OAuth state: {exc}", status_code=400) from exc

    ws_id = uuid.UUID(str(state_claims["workspace_id"]))
    oauth_cfg = await get_or_bootstrap_google_client(db, ws_id, cfg)
    if oauth_cfg is None:
        raise AppError("GOOGLE_OAUTH_NOT_CONFIGURED", "Google OAuth client is not configured.", status_code=412)

    redirect_uri = (payload.redirectUri or state_claims.get("redirect_uri") or oauth_cfg.redirect_uri).strip()
    client_secret = decrypt_secret(oauth_cfg.encrypted_client_secret, cfg)
    token_data = await exchange_google_code(
        code=payload.code,
        client_id=oauth_cfg.client_id,
        client_secret=client_secret,
        redirect_uri=redirect_uri,
    )
    access_token = str(token_data.get("access_token", ""))
    if not access_token:
        raise AppError("GOOGLE_OAUTH_EXCHANGE_FAILED", "Google did not return an access_token.", status_code=401)

    userinfo = await fetch_google_userinfo(access_token)
    google_sub = str(userinfo.get("sub", "")).strip()
    email = str(userinfo.get("email", "")).strip().lower()
    name = str(userinfo.get("name") or email.split("@")[0])
    if not google_sub or not email:
        raise AppError("GOOGLE_USERINFO_FAILED", "Google profile did not include email and subject.", status_code=401)

    # Link to existing authenticated user if state carries user_id, otherwise sign in / provision developer account
    linked_user_id = state_claims.get("user_id")
    user: User | None = None
    ws: Workspace | None = None
    org: Organization | None = None
    role_name = "developer"

    if linked_user_id:
        try:
            user = await find_one(db, User, {"id": uuid.UUID(str(linked_user_id))})
        except ValueError:
            user = None
        if user is not None:
            ws = await find_one(db, Workspace, {"id": ws_id})
            org = await find_one(db, Organization, {"id": ws.organization_id}) if ws else None
            mem = await find_one(db, Membership, {"user_id": user.id, "workspace_id": ws_id})
            role = await find_one(db, Role, {"id": mem.role_id}) if mem else None
            role_name = role.name if role else "developer"

    if user is None or ws is None or org is None:
        user, ws, org, role_name = await provision_or_login_google_user(
            db, ws_id, google_sub=google_sub, email=email, name=name
        )

    conn = await upsert_user_google_connection(
        db,
        workspace_id=ws.id,
        user_id=user.id,
        google_sub=google_sub,
        email=email,
        token_response=token_data,
        settings=cfg,
    )

    nexus_jwt = create_oauth_access_token(
        subject=user.external_sub,
        email=user.email,
        name=user.name,
        role=role_name,
        organization_id=str(org.id),
        workspace_id=str(ws.id),
        settings=cfg,
    )

    servers = await list_google_oauth_servers(db, ws.id)
    granted_set = set(conn.granted_scopes)
    connected_server_ids = [
        str(srv.id) for srv in servers if all(s in granted_set for s in get_server_required_scopes(srv))
    ]

    session = AuthSessionOut(
        user=UserOut(
            id=str(user.id),
            email=user.email,
            name=user.name,
            role=role_name,  # type: ignore[arg-type]
            department=user.department,
            organization=org.name,
            organizationId=str(org.id),
            workspace=ws.name,
            workspaceId=str(ws.id),
            mfaEnabled=True,
            lastLoginAt=user.last_login_at,
        ),
        accessToken=nexus_jwt,
        expiresAt=datetime.now(UTC) + timedelta(hours=8),
        authMode="oidc_jwt",
    )
    return GoogleOAuthCallbackOut(
        session=session,
        connectedEmail=conn.provider_email,
        grantedScopes=conn.granted_scopes,
        connectedServerIds=connected_server_ids,
    )


@router.get("/google/status", response_model=GoogleConnectionStatusOut)
async def get_google_connection_status(
    principal: Annotated[Principal, Depends(get_current_principal)],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> GoogleConnectionStatusOut:
    cfg = get_settings()
    ws_id = uuid.UUID(principal.workspace_id)
    oauth_cfg = await get_or_bootstrap_google_client(db, ws_id, cfg)
    servers = await list_google_oauth_servers(db, ws_id)

    conn: UserOAuthConnection | None = None
    try:
        user_uuid = uuid.UUID(principal.user_id)
        conn = await find_one(
            db,
            UserOAuthConnection,
            {"workspace_id": ws_id, "user_id": user_uuid, "provider": "google", "status": "connected"},
        )
    except ValueError:
        conn = None

    granted = set(conn.granted_scopes) if conn else set()
    srv_states: list[GoogleServerConnectionStateOut] = []
    for srv in servers:
        req = get_server_required_scopes(srv)
        missing = [s for s in req if s not in granted]
        srv_states.append(
            GoogleServerConnectionStateOut(
                serverId=str(srv.id),
                name=srv.name,
                namespace=srv.namespace,
                connected=conn is not None and len(missing) == 0,
                missingScopes=missing,
            )
        )

    return GoogleConnectionStatusOut(
        configured=oauth_cfg is not None,
        connected=conn is not None,
        email=conn.provider_email if conn else None,
        grantedScopes=list(conn.granted_scopes) if conn else [],
        servers=srv_states,
    )


@router.delete("/google/disconnect")
async def disconnect_google_account(
    principal: Annotated[Principal, Depends(get_current_principal)],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> dict[str, bool]:
    ws_id = uuid.UUID(principal.workspace_id)
    try:
        user_uuid = uuid.UUID(principal.user_id)
    except ValueError:
        return {"disconnected": True}
    await disconnect_user_google(db, workspace_id=ws_id, user_id=user_uuid, settings=get_settings())
    return {"disconnected": True}


@router.get("/google/admin-config", response_model=GoogleAdminConfigOut)
async def get_google_admin_config(
    principal: Annotated[Principal, Depends(require_permission("servers:write"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> GoogleAdminConfigOut:
    cfg = get_settings()
    ws_id = uuid.UUID(principal.workspace_id)
    oauth_cfg = await get_or_bootstrap_google_client(db, ws_id, cfg)
    return GoogleAdminConfigOut(**mask_google_client_config(oauth_cfg, cfg.google_oauth_redirect_uri))


@router.put("/google/admin-config", response_model=GoogleAdminConfigOut)
async def update_google_admin_config(
    payload: GoogleAdminConfigUpdate,
    principal: Annotated[Principal, Depends(require_permission("servers:write"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> GoogleAdminConfigOut:
    cfg = get_settings()
    ws_id = uuid.UUID(principal.workspace_id)
    client_id = payload.clientId or ""
    client_secret = payload.clientSecret
    project_id = payload.projectId
    redirect_uri = payload.redirectUri

    if payload.rawJson and payload.rawJson.strip():
        parsed_id, parsed_secret, parsed_proj, _ = parse_google_oauth_json(payload.rawJson)
        client_id = parsed_id
        client_secret = parsed_secret
        if parsed_proj and not project_id:
            project_id = parsed_proj

    if not client_id.strip():
        raise AppError("MISSING_CLIENT_ID", "Google OAuth clientId or rawJson is required.", status_code=422)

    saved = await upsert_google_client_config(
        db,
        ws_id,
        client_id=client_id,
        client_secret=client_secret,
        project_id=project_id,
        redirect_uri=redirect_uri,
        configured_by=principal.name,
        settings=cfg,
    )
    return GoogleAdminConfigOut(**mask_google_client_config(saved, cfg.google_oauth_redirect_uri))


@router.post("/atlassian/start", response_model=AtlassianOAuthStartOut)
async def start_atlassian_oauth(
    payload: AtlassianOAuthStartRequest,
    principal: Annotated[Principal, Depends(get_current_principal)],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> AtlassianOAuthStartOut:
    cfg = get_settings()
    ws_id = uuid.UUID(principal.workspace_id)
    oauth_cfg = await get_or_bootstrap_atlassian_client(db, ws_id, cfg)
    if oauth_cfg is None:
        raise AppError(
            "ATLASSIAN_OAUTH_NOT_CONFIGURED",
            "Administrator has not configured Atlassian (Jira) OAuth credentials yet.",
            status_code=412,
        )

    servers = await list_atlassian_oauth_servers(db, ws_id)
    requested_ids = set(payload.serverIds) if payload.serverIds else None
    selected = [s for s in servers if requested_ids is None or str(s.id) in requested_ids]

    scopes: list[str] = []
    for srv in selected:
        for sc in get_atlassian_server_required_scopes(srv):
            if sc not in scopes:
                scopes.append(sc)
    if not scopes:
        scopes = ["read:jira-work", "write:jira-work", "read:jira-user", "offline_access"]

    redirect_uri = (payload.redirectUri or oauth_cfg.redirect_uri or cfg.atlassian_oauth_redirect_uri).strip()
    state = sign_oauth_state(
        {
            "provider": "atlassian",
            "workspace_id": str(ws_id),
            "user_id": principal.user_id,
            "server_ids": [str(s.id) for s in selected],
            "redirect_uri": redirect_uri,
        },
        cfg,
    )
    auth_url = build_atlassian_authorize_url(
        client_id=oauth_cfg.client_id,
        redirect_uri=redirect_uri,
        scopes=scopes,
        state=state,
    )
    return AtlassianOAuthStartOut(authUrl=auth_url, scopes=scopes, redirectUri=redirect_uri)


@router.post("/atlassian/callback", response_model=AtlassianOAuthCallbackOut)
async def complete_atlassian_oauth(
    payload: AtlassianOAuthCallbackRequest,
    principal: Annotated[Principal, Depends(get_current_principal)],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> AtlassianOAuthCallbackOut:
    cfg = get_settings()
    try:
        state_claims = verify_oauth_state(payload.state, cfg)
    except Exception as exc:
        raise AppError("INVALID_OAUTH_STATE", f"Invalid or expired Atlassian OAuth state: {exc}", status_code=400) from exc

    if state_claims.get("user_id") and str(state_claims["user_id"]) != principal.user_id:
        raise AppError("INVALID_OAUTH_STATE", "OAuth state does not belong to the signed-in user.", status_code=403)

    ws_id = uuid.UUID(principal.workspace_id)
    user_uuid = uuid.UUID(principal.user_id)
    oauth_cfg = await get_or_bootstrap_atlassian_client(db, ws_id, cfg)
    if oauth_cfg is None:
        raise AppError("ATLASSIAN_OAUTH_NOT_CONFIGURED", "Atlassian OAuth client is not configured.", status_code=412)

    redirect_uri = (payload.redirectUri or state_claims.get("redirect_uri") or oauth_cfg.redirect_uri).strip()
    client_secret = decrypt_secret(oauth_cfg.encrypted_client_secret, cfg)
    token_data = await exchange_atlassian_code(
        code=payload.code,
        client_id=oauth_cfg.client_id,
        client_secret=client_secret,
        redirect_uri=redirect_uri,
    )
    access_token = str(token_data.get("access_token", ""))
    if not access_token:
        raise AppError("ATLASSIAN_OAUTH_EXCHANGE_FAILED", "Atlassian did not return an access_token.", status_code=401)

    resources = await fetch_atlassian_accessible_resources(access_token)
    if not resources:
        raise AppError(
            "ATLASSIAN_NO_JIRA_SITE",
            "Your Atlassian account has no accessible Jira Cloud site.",
            status_code=400,
        )
    primary_site = resources[0]
    cloud_id = str(primary_site.get("id", ""))
    site_url = str(primary_site.get("url", ""))
    site_name = str(primary_site.get("name", "Jira Cloud"))

    me = await fetch_jira_myself(access_token, cloud_id)
    account_id = str(me.get("accountId") or principal.user_id)
    email = str(me.get("emailAddress") or principal.email).strip().lower()
    display_name = str(me.get("displayName") or principal.name)

    conn = await upsert_user_atlassian_connection(
        db,
        workspace_id=ws_id,
        user_id=user_uuid,
        account_id=account_id,
        email=email,
        display_name=display_name,
        cloud_id=cloud_id,
        site_url=site_url,
        site_name=site_name,
        token_response=token_data,
        settings=cfg,
    )

    servers = await list_atlassian_oauth_servers(db, ws_id)
    granted = set(conn.granted_scopes)
    connected_server_ids = [
        str(srv.id)
        for srv in servers
        if all(s in granted for s in get_atlassian_server_required_scopes(srv) if s != "offline_access")
    ]
    return AtlassianOAuthCallbackOut(
        connectedEmail=conn.provider_email,
        displayName=display_name,
        siteUrl=site_url,
        siteName=site_name,
        grantedScopes=conn.granted_scopes,
        connectedServerIds=connected_server_ids,
    )


@router.get("/atlassian/status", response_model=AtlassianConnectionStatusOut)
async def get_atlassian_connection_status(
    principal: Annotated[Principal, Depends(get_current_principal)],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> AtlassianConnectionStatusOut:
    cfg = get_settings()
    ws_id = uuid.UUID(principal.workspace_id)
    oauth_cfg = await get_or_bootstrap_atlassian_client(db, ws_id, cfg)
    servers = await list_atlassian_oauth_servers(db, ws_id)

    conn: UserOAuthConnection | None = None
    try:
        user_uuid = uuid.UUID(principal.user_id)
        conn = await find_one(
            db,
            UserOAuthConnection,
            {"workspace_id": ws_id, "user_id": user_uuid, "provider": "atlassian", "status": "connected"},
        )
    except ValueError:
        conn = None

    granted = set(conn.granted_scopes) if conn else set()
    srv_states: list[GoogleServerConnectionStateOut] = []
    for srv in servers:
        req = [s for s in get_atlassian_server_required_scopes(srv) if s != "offline_access"]
        missing = [s for s in req if s not in granted]
        srv_states.append(
            GoogleServerConnectionStateOut(
                serverId=str(srv.id),
                name=srv.name,
                namespace=srv.namespace,
                connected=conn is not None and len(missing) == 0,
                missingScopes=missing,
            )
        )

    meta = (conn.metadata_json or {}) if conn else {}
    return AtlassianConnectionStatusOut(
        configured=oauth_cfg is not None,
        connected=conn is not None,
        email=conn.provider_email if conn else None,
        displayName=meta.get("display_name") if conn else None,
        siteUrl=meta.get("site_url") if conn else None,
        siteName=meta.get("site_name") if conn else None,
        grantedScopes=list(conn.granted_scopes) if conn else [],
        servers=srv_states,
    )


@router.delete("/atlassian/disconnect")
async def disconnect_atlassian_account(
    principal: Annotated[Principal, Depends(get_current_principal)],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> dict[str, bool]:
    ws_id = uuid.UUID(principal.workspace_id)
    try:
        user_uuid = uuid.UUID(principal.user_id)
    except ValueError:
        return {"disconnected": True}
    await disconnect_user_atlassian(db, workspace_id=ws_id, user_id=user_uuid)
    return {"disconnected": True}


@router.get("/atlassian/admin-config", response_model=AtlassianAdminConfigOut)
async def get_atlassian_admin_config(
    principal: Annotated[Principal, Depends(require_permission("servers:write"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> AtlassianAdminConfigOut:
    cfg = get_settings()
    ws_id = uuid.UUID(principal.workspace_id)
    oauth_cfg = await get_or_bootstrap_atlassian_client(db, ws_id, cfg)
    return AtlassianAdminConfigOut(**mask_atlassian_client_config(oauth_cfg, cfg.atlassian_oauth_redirect_uri))


@router.put("/atlassian/admin-config", response_model=AtlassianAdminConfigOut)
async def update_atlassian_admin_config(
    payload: AtlassianAdminConfigUpdate,
    principal: Annotated[Principal, Depends(require_permission("servers:write"))],
    db: Annotated[MongoDatabase, Depends(get_db)],
) -> AtlassianAdminConfigOut:
    cfg = get_settings()
    ws_id = uuid.UUID(principal.workspace_id)
    saved = await upsert_atlassian_client_config(
        db,
        ws_id,
        client_id=payload.clientId,
        client_secret=payload.clientSecret,
        redirect_uri=payload.redirectUri,
        configured_by=principal.name,
        settings=cfg,
    )
    return AtlassianAdminConfigOut(**mask_atlassian_client_config(saved, cfg.atlassian_oauth_redirect_uri))
