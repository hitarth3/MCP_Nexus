# Production Deployment & Operations

## Docker Compose Architecture & Profiles

`docker-compose.yml` supports modular startup profiles on an isolated `nexus_internal` bridge network with non-root runtime containers (`backend/Dockerfile`, `Dockerfile.frontend`, `backend/Dockerfile.mcp-servers`):

| Profile | Services Included | Purpose |
| :--- | :--- | :--- |
| *(default)* | `redis`, `api`, `worker`, `beat` | Core backend API & background tasks (with external/Atlas MongoDB & Pinecone) |
| `local-db` | `mongodb` | Optional local MongoDB 8.0 container |
| `monitoring` | `otel-collector`, `prometheus`, `grafana` | OpenTelemetry + Prometheus alerts + Grafana dashboards |
| `mcp-servers` | `mcp-servers` | Isolated read-only non-root container (`cap_drop: ALL`) |
| `edge` | `frontend`, `nginx` | Nginx reverse proxy with unbuffered `/mcp` streaming & SPA static host |
| `auth` | `keycloak` | OIDC realm (`infra/keycloak/mcp-nexus-realm.json`) |
| `full` | All services above | Complete enterprise topology |

## Reverse Proxy & Streaming Configuration (`infra/nginx/nginx.conf`)
- Proxies `/mcp` with `proxy_buffering off`, `proxy_cache off`, `chunked_transfer_encoding on`, and `proxy_read_timeout 3600s` so Streamable HTTP & SSE frames never stall.
- Upgrades WebSockets cleanly on `/api/v1/ws`.
- Restricts `/metrics` access strictly to RFC1918/private CIDR blocks.
- Includes TLS 1.2/1.3 listener instructions (`ssl_certificate` / `ssl_certificate_key`) and security headers.

## Observability & Alerting
- **Prometheus Alerts (`infra/prometheus/alerts.yml`):**
  - `McpServerDisconnectedRepeated` (critical when `mcp_nexus_server_health_status == 0` for 3m)
  - `McpHighExecutionErrorRate` (warning when failure rate > 15% over 5m)
  - `McpGrowingExecutionQueue` (warning when active executions > 25 for 2m)
  - `McpSuspiciousSecurityEventSpike` (critical when >= 3 high/critical security events occur within 10m)
- **Grafana Provisioning:** Automatically loads Prometheus datasource and two dashboards (`service-health.json`, `mcp-performance-security.json`) under `infra/grafana/`.

## Backup, Restore & Secret Rotation
```bash
# Backup PostgreSQL cleanly
./infra/scripts/backup_postgres.sh ./backups

# Restore PostgreSQL from custom dump
./infra/scripts/restore_postgres.sh ./backups/mcp_nexus_YYYYMMDDTHHMMSSZ.dump
```
- **Production Secrets:** Set `APP_ENV=production`, `ENABLE_DEV_AUTH=false`, rotate `CREDENTIAL_ENCRYPTION_KEY` (valid Fernet key), and rotate `DEV_JWT_SECRET` (validated by `Settings.validate_production_safety` on boot).
- **Optional Kubernetes:** Ready-to-adapt Deployment & Service manifests are located in `infra/k8s/deployment.yaml` (`runAsNonRoot: true`, `capabilities.drop: ["ALL"]`, readiness probes, resource requests/limits).
