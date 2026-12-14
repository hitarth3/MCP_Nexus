# MCP Protocol & Universal Gateway

MCP Nexus builds directly on the official Python MCP SDK (`mcp==1.30.0`).

## Supported Protocol Revisions & Transports

- **Supported Revisions:** `2024-11-05`, `2025-03-26`, `2025-06-18`, `2025-11-25` (`LATEST_PROTOCOL_VERSION`).
- **Upstream Client Transports (`app/mcp/transports.py`):**
  - `stdio`: `StdioServerParameters` + `stdio_client`, sanitized minimal environment allowlist, forbidden shell/linker env key rejection, and `os.devnull` stderr isolation.
  - `streamable_http`: `streamable_http_client` via `httpx.AsyncClient(follow_redirects=False)` with SSRF + DNS rebinding checks.
  - `sse`: Optional legacy SSE compatibility client (`sse_client`).
- **Downstream Universal Gateway (`/mcp`, `app/mcp/downstream_gateway.py`):**
  - Powered by `StreamableHTTPSessionManager`.
  - Requires Bearer JWT (`Authorization: Bearer <jwt>`) or `X-Client-ID` / `X-Client-Secret`.
  - Advertises upstream tools under SEP-986 compliant namespaced identifiers (`<namespace>.<tool_name>`, bounded to `<= 128` chars with deterministic SHA-256 suffix on truncation).
  - Maps resources cleanly using collision-free `nexus://<namespace>/<encoded_uri>` URIs and exposes namespaced prompts (`<namespace>.<prompt>`).
  - Routes `tools/call` strictly through `ExecutionLifecycleService` and `MCPFirewall` — never exposing unauthorized workspace capabilities.

## Downstream Protocol Sequence

```mermaid
sequenceDiagram
    participant Client as External MCP Host
    participant GW as /mcp Gateway (Streamable HTTP)
    participant Auth as JWT / ApiClient Guard
    participant Router as Execution Router
    participant Up as Upstream STDIO/HTTP Server

    Client->>GW: POST /mcp (initialize)
    GW->>Auth: Validate Bearer JWT or X-Client-Secret
    Auth-->>GW: Principal + Workspace Scope
    GW-->>Client: InitializeResult (negotiated revision)
    Client->>GW: tools/list (cursor pagination)
    GW-->>Client: Authorized workspace tools
    Client->>GW: tools/call (namespace.tool, args)
    GW->>Router: Firewall -> JSON Schema -> Circuit Breaker
    Router->>Up: ClientSession.call_tool(tool, args)
    Up-->>Router: CallToolResult
    Router-->>GW: Redacted, size-bounded result
    GW-->>Client: MCP CallToolResult
```

## Explicitly Unsupported / Experimental Boundaries

- **Credential Elicitation:** Collecting API keys/passwords via interactive MCP elicitation forms is intentionally disabled by security policy.
- **Unrestricted Shell Execution:** Arbitrary administrator shell commands (`sh`, `bash`, metacharacters) are blocked for STDIO server registration.
- **Ambiguous Interrupted Mutating Jobs:** Non-idempotent write operations interrupted mid-flight by worker crashes are marked `timed_out` during reconciliation rather than auto-retried.
