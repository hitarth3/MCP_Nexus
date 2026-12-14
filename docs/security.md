# Security Architecture & Threat Model

MCP Nexus treats tool metadata, upstream resources, prompts, LLM outputs, and client headers as untrusted unless deterministically verified.

## Defense-in-Depth Controls

1. **Centralized `MCPFirewall` (`app/security/firewall.py`):**
   - Intercepts every tool call from Playground, Tool Explorer, AI Assistant, DAG Workflows, and the `/mcp` Gateway.
   - Enforces workspace ownership, server enabled state, RBAC permissions (`ROLE_PERMISSIONS`), and `PolicyEngine` rules.
   - **Advisory Annotation Handling:** `readOnlyHint` annotations are never trusted blindly — tools whose names or descriptions mutate/delete state override optimistic hints and trigger write/approval controls.
   - **Schema Drift Quarantine:** Tools whose schemas or descriptions mutated (`schema_drift_detected = True`) emit `SecurityEvent` records and require explicit approval (or deny on `community`/`untrusted` servers).

2. **MCP Threat Protection (`app/security/threat_detector.py`):**
   - Scans tool descriptions during discovery AND arguments/outputs at runtime for indirect prompt injection, hidden zero-width Unicode (`\u200b`..`\ufeff`), tool poisoning instructions, command pipelines (`curl ... | sh`), path traversal (`../`), cloud metadata IPs, and secret leaks (`sk-...`, `ghp_...`, private keys).

3. **SSRF, DNS Rebinding & Remote OAuth (`app/mcp/security.py`):**
   - Upstream URLs forbid `user:pass@` userinfo, require `https://` when `APP_ENV=production`, disable HTTP redirects (`follow_redirects=False`), block cloud metadata endpoints (`169.254.169.254`, `metadata.google.internal`), resolve hostnames via `socket.getaddrinfo` to block DNS rebinding to loopback/link-local/RFC1918 space unless explicitly allowlisted, and isolate downstream gateway tokens from upstream credentials.
   - `validate_oauth_resource_token` checks JWT issuer, audience, expiration, scopes, and MCP `resource` URI binding.

4. **Local STDIO Server Isolation (`app/mcp/transports.py`, `backend/Dockerfile.mcp-servers`):**
   - Prohibits direct shells (`sh`, `bash`, `zsh`), shell metacharacters, `..` traversal, and `LD_PRELOAD`/`DYLD_INSERT_LIBRARIES`.
   - Passes a minimal clean environment allowlist; Docker Compose `mcp-servers` profile enforces non-root user, `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges`, `tmpfs` `/tmp`, and CPU/RAM cgroup bounds.

5. **Credential Security & App Hardening (`app/core/security.py`, `app/core/middleware.py`):**
   - Authenticated Fernet encryption (`CREDENTIAL_ENCRYPTION_KEY`) for upstream server credentials and LLM provider keys; secrets are never persisted in browser storage or returned unmasked.
   - Per-IP sliding-window rate limiter (`HTTP 429` + `Retry-After`), 1 MiB body size limit (`413`), strict CORS origins, `Content-Security-Policy`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Strict-Transport-Security` (non-dev), and cryptographically hashed `arguments_hash` approval binding (`ApprovalService`).
