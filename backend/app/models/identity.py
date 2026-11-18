import uuid
from datetime import datetime
from typing import Any, ClassVar

from pydantic import Field

from app.db.base import MongoDocument, TimestampMixin


class Organization(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "organizations"

    name: str
    slug: str


class Workspace(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "workspaces"

    organization_id: uuid.UUID
    name: str
    slug: str
    environment: str = "development"


class User(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "users"

    external_sub: str
    email: str
    name: str
    department: str = "Platform Engineering"
    mfa_enabled: bool = False
    is_active: bool = True
    last_login_at: datetime | None = None


class Role(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "roles"

    name: str
    description: str = ""


class Permission(MongoDocument):
    collection_name: ClassVar[str] = "permissions"

    code: str
    description: str = ""


class RolePermission(MongoDocument):
    collection_name: ClassVar[str] = "role_permissions"

    role_id: uuid.UUID
    permission_id: uuid.UUID


class Membership(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "memberships"

    user_id: uuid.UUID
    organization_id: uuid.UUID
    workspace_id: uuid.UUID
    role_id: uuid.UUID
    status: str = "active"


class ApiClient(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "api_clients"

    workspace_id: uuid.UUID
    name: str
    client_id: str
    secret_hash: str
    scopes: list[str] = Field(default_factory=list)
    role_name: str = "operator"
    status: str = "active"
    last_used_at: datetime | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class GoogleOAuthClientConfig(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "google_oauth_clients"

    workspace_id: uuid.UUID
    client_id: str
    encrypted_client_secret: str
    project_id: str = ""
    redirect_uri: str = "http://localhost:5173/auth/google/callback"
    configured_by: str = "Administrator"


class UserOAuthConnection(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "user_oauth_connections"

    workspace_id: uuid.UUID
    user_id: uuid.UUID
    provider: str = "google"
    provider_sub: str
    provider_email: str
    granted_scopes: list[str] = Field(default_factory=list)
    encrypted_tokens: str
    status: str = "connected"
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class AtlassianOAuthClientConfig(MongoDocument, TimestampMixin):
    collection_name: ClassVar[str] = "atlassian_oauth_clients"

    workspace_id: uuid.UUID
    client_id: str
    encrypted_client_secret: str
    redirect_uri: str = "http://localhost:5173/auth/atlassian/callback"
    configured_by: str = "Administrator"
