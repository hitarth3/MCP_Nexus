import uuid
from datetime import UTC, datetime

from app.core.config import get_settings
from app.db.base import find_one, insert_doc, insert_many_docs
from app.db.indexes import ensure_indexes
from app.db.session import MongoDatabase
from app.models.identity import (
    Membership,
    Organization,
    Permission,
    Role,
    RolePermission,
    User,
    Workspace,
)
from app.security.rbac import ROLE_PERMISSIONS

SEED_ORG_ID = uuid.UUID("10000000-0000-4000-8000-000000000001")
SEED_WS_ID = uuid.UUID("20000000-0000-4000-8000-000000000001")
SEED_WS_STAGING_ID = uuid.UUID("20000000-0000-4000-8000-000000000002")


async def seed_database(db: MongoDatabase) -> None:
    """Idempotent structural bootstrap for Organizations, Workspaces, RBAC Roles/Permissions, and Admin accounts.

    Contains zero sample MCP servers, tools, credentials, executions, logs, or fake telemetry.
    """
    await ensure_indexes(db)

    existing_org = await find_one(db, Organization, {"id": SEED_ORG_ID})
    if existing_org is not None:
        return

    now = datetime.now(UTC)

    org = Organization(id=SEED_ORG_ID, name="MCP Nexus Enterprise", slug="mcp-nexus")
    ws_prod = Workspace(
        id=SEED_WS_ID,
        organization_id=SEED_ORG_ID,
        name="production",
        slug="production",
        environment="production",
    )
    ws_stage = Workspace(
        id=SEED_WS_STAGING_ID,
        organization_id=SEED_ORG_ID,
        name="staging",
        slug="staging",
        environment="staging",
    )
    await insert_doc(db, org)
    await insert_many_docs(db, [ws_prod, ws_stage])

    # RBAC Roles & Permissions
    perm_map: dict[str, Permission] = {}
    all_codes = sorted({p for perms in ROLE_PERMISSIONS.values() for p in perms})
    perm_docs: list[Permission] = []
    for code in all_codes:
        perm = Permission(code=code, description=f"Permission for {code}")
        perm_docs.append(perm)
        perm_map[code] = perm
    await insert_many_docs(db, perm_docs)

    role_map: dict[str, Role] = {}
    role_docs: list[Role] = []
    rp_docs: list[RolePermission] = []
    for role_name, perms in ROLE_PERMISSIONS.items():
        role = Role(name=role_name, description=f"{role_name.capitalize()} role")
        role_docs.append(role)
        role_map[role_name] = role
        for code in perms:
            rp_docs.append(RolePermission(role_id=role.id, permission_id=perm_map[code].id))
    await insert_many_docs(db, role_docs)
    await insert_many_docs(db, rp_docs)

    # Bootstrap initial role identities (no passwords/API secrets hardcoded)
    settings = get_settings()
    bootstrap_users = [
        ("30000000-0000-4000-8000-000000000001", "kc-admin", "admin@mcpnexus.dev", "Workspace Admin", "Platform", True, "administrator"),
    ]
    if settings.enable_dev_auth and settings.app_env != "production":
        bootstrap_users.extend(
            [
                ("30000000-0000-4000-8000-000000000002", "kc-dev", "developer@mcpnexus.dev", "Platform Developer", "Engineering", True, "developer"),
                ("30000000-0000-4000-8000-000000000003", "kc-ops", "operator@mcpnexus.dev", "Site Reliability", "Operations", True, "operator"),
                ("30000000-0000-4000-8000-000000000004", "kc-viewer", "viewer@mcpnexus.dev", "Read-Only Auditor", "Security", False, "viewer"),
            ]
        )

    user_docs: list[User] = []
    membership_docs: list[Membership] = []
    for uid, sub, email, name, dept, mfa, rname in bootstrap_users:
        u = User(
            id=uuid.UUID(uid),
            external_sub=sub,
            email=email,
            name=name,
            department=dept,
            mfa_enabled=mfa,
            is_active=True,
            last_login_at=now,
        )
        user_docs.append(u)
        membership_docs.append(
            Membership(
                user_id=u.id,
                organization_id=SEED_ORG_ID,
                workspace_id=SEED_WS_ID,
                role_id=role_map[rname].id,
                status="active",
            )
        )
    await insert_many_docs(db, user_docs)
    await insert_many_docs(db, membership_docs)
