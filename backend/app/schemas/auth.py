from datetime import datetime

from pydantic import BaseModel, EmailStr, Field

from app.schemas.common import UserRole


class OrganizationOut(BaseModel):
    id: str
    name: str
    slug: str


class WorkspaceOut(BaseModel):
    id: str
    organizationId: str
    name: str
    slug: str
    environment: str


class UserOut(BaseModel):
    id: str
    email: str
    name: str
    role: UserRole
    department: str
    organization: str
    organizationId: str
    workspace: str
    workspaceId: str
    mfaEnabled: bool
    lastLoginAt: datetime | None = None


class AuthConfigOut(BaseModel):
    mode: str
    keycloakEnabled: bool
    devAuthEnabled: bool
    issuer: str
    authUrl: str
    tokenUrl: str
    clientId: str
    audience: str


class DevTokenRequest(BaseModel):
    email: EmailStr
    role: UserRole = "administrator"
    workspaceId: str | None = None


class PkceExchangeRequest(BaseModel):
    code: str
    codeVerifier: str
    redirectUri: str


class AuthSessionOut(BaseModel):
    user: UserOut
    accessToken: str
    expiresAt: datetime
    authMode: str


class ApiClientCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    scopes: list[str] = Field(default_factory=lambda: ["tools:read", "servers:read"])
    roleName: UserRole = "operator"


class ApiClientOut(BaseModel):
    id: str
    name: str
    clientId: str
    scopes: list[str]
    roleName: UserRole
    lastUsed: str
    status: str
    rawSecretOnce: str | None = None


class GoogleOAuthServiceItemOut(BaseModel):
    serverId: str
    name: str
    namespace: str
    description: str
    scopes: list[str]


class GoogleAvailableServicesOut(BaseModel):
    configured: bool
    redirectUri: str
    services: list[GoogleOAuthServiceItemOut]


class GoogleOAuthStartRequest(BaseModel):
    serverIds: list[str] | None = None
    redirectUri: str | None = None
    workspaceId: str | None = None


class GoogleOAuthStartOut(BaseModel):
    authUrl: str
    scopes: list[str]
    redirectUri: str


class GoogleOAuthCallbackRequest(BaseModel):
    code: str = Field(min_length=1)
    state: str = Field(min_length=1)
    redirectUri: str | None = None


class GoogleOAuthCallbackOut(BaseModel):
    session: AuthSessionOut
    connectedEmail: str
    grantedScopes: list[str]
    connectedServerIds: list[str]


class GoogleServerConnectionStateOut(BaseModel):
    serverId: str
    name: str
    namespace: str
    connected: bool
    missingScopes: list[str]


class GoogleConnectionStatusOut(BaseModel):
    configured: bool
    connected: bool
    email: str | None = None
    grantedScopes: list[str] = Field(default_factory=list)
    servers: list[GoogleServerConnectionStateOut] = Field(default_factory=list)


class GoogleAdminConfigOut(BaseModel):
    configured: bool
    clientId: str
    clientSecretPreview: str
    projectId: str
    redirectUri: str


class GoogleAdminConfigUpdate(BaseModel):
    rawJson: str | None = None
    clientId: str | None = None
    clientSecret: str | None = None
    projectId: str = ""
    redirectUri: str | None = None


class AtlassianOAuthStartRequest(BaseModel):
    serverIds: list[str] | None = None
    redirectUri: str | None = None


class AtlassianOAuthStartOut(BaseModel):
    authUrl: str
    scopes: list[str]
    redirectUri: str


class AtlassianOAuthCallbackRequest(BaseModel):
    code: str = Field(min_length=1)
    state: str = Field(min_length=1)
    redirectUri: str | None = None


class AtlassianOAuthCallbackOut(BaseModel):
    connectedEmail: str
    displayName: str
    siteUrl: str
    siteName: str
    grantedScopes: list[str]
    connectedServerIds: list[str]


class AtlassianConnectionStatusOut(BaseModel):
    configured: bool
    connected: bool
    email: str | None = None
    displayName: str | None = None
    siteUrl: str | None = None
    siteName: str | None = None
    grantedScopes: list[str] = Field(default_factory=list)
    servers: list[GoogleServerConnectionStateOut] = Field(default_factory=list)


class AtlassianAdminConfigOut(BaseModel):
    configured: bool
    clientId: str
    clientSecretPreview: str
    redirectUri: str


class AtlassianAdminConfigUpdate(BaseModel):
    clientId: str = Field(min_length=4)
    clientSecret: str | None = None
    redirectUri: str | None = None
