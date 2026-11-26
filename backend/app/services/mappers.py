from app.core.security import mask_secret_preview
from app.models.execution import Execution
from app.models.governance import Approval, AuditLog, Policy, SecurityEvent
from app.models.mcp import (
    McpPrompt,
    McpResource,
    McpResourceTemplate,
    McpServer,
    McpTool,
    ProtocolMessage,
    ServerCapability,
    ServerConnectionMetadata,
    ToolSchemaVersion,
)
from app.models.workflow import Workflow, WorkflowRun, WorkflowStepRun
from app.schemas.governance import (
    ApprovalOut,
    AuditLogOut,
    ExecutionOut,
    PolicyConditions,
    PolicyOut,
    SecurityEventOut,
)
from app.schemas.mcp import (
    HttpServerConfig,
    PromptArgumentOut,
    PromptOut,
    ProtocolMessageOut,
    ResourceOut,
    ResourceTemplateOut,
    ServerAuthConfig,
    ServerOut,
    StdioServerConfig,
    ToolOut,
)
from app.schemas.orchestration import (
    WorkflowOut,
    WorkflowRunOut,
    WorkflowRunStepOut,
)

LIFECYCLE_TO_UI_STATUS = {
    "queued": "pending_approval",
    "validating": "pending_approval",
    "awaiting_approval": "pending_approval",
    "running": "pending_approval",
    "succeeded": "success",
    "failed": "error",
    "cancelled": "cancelled",
    "timed_out": "timeout",
}


def map_server(
    srv: McpServer,
    meta: ServerConnectionMetadata | None,
    cap: ServerCapability | None,
) -> ServerOut:
    stdio_cfg = None
    if srv.stdio_config:
        env_refs = {k: mask_secret_preview(str(v)) for k, v in (srv.stdio_config.get("envRefs") or {}).items()}
        stdio_cfg = StdioServerConfig(
            command=str(srv.stdio_config.get("command", "")),
            args=list(srv.stdio_config.get("args", [])),
            envRefs=env_refs,
            cwd=srv.stdio_config.get("cwd"),
        )

    http_cfg = None
    if srv.http_config:
        http_cfg = HttpServerConfig(
            endpointUrl=str(srv.http_config.get("endpointUrl", "")),
            authType=str(srv.http_config.get("authType", "none")),
            credentialRef=mask_secret_preview(srv.http_config.get("credentialRef"))
            if srv.http_config.get("credentialRef")
            else None,
            timeoutMs=int(srv.http_config.get("timeoutMs", 15000)),
        )

    auth_cfg = None
    if srv.auth_config:
        auth_cfg = ServerAuthConfig.model_validate(srv.auth_config)

    return ServerOut(
        id=str(srv.id),
        name=srv.name,
        namespace=srv.namespace,
        description=srv.description,
        transport=srv.transport,  # type: ignore[arg-type]
        status=srv.status,  # type: ignore[arg-type]
        enabled=srv.enabled,
        protocolVersion=srv.protocol_version,
        supportsLifecycleInit=srv.supports_lifecycle_init,
        trustLevel=srv.trust_level,
        toolCount=cap.tool_count if cap else 0,
        resourceCount=cap.resource_count if cap else 0,
        promptCount=cap.prompt_count if cap else 0,
        latencyMs=meta.latency_ms if meta else None,
        uptimePercent=meta.uptime_percent if meta else 100.0,
        lastHealthCheck=(meta.last_health_check if meta and meta.last_health_check else srv.updated_at),
        lastSyncedAt=(meta.last_synced_at if meta and meta.last_synced_at else srv.updated_at),
        tags=list(srv.tags or []),
        ownerTeam=srv.owner_team,
        stdioConfig=stdio_cfg,
        httpConfig=http_cfg,
        authConfig=auth_cfg,
        capabilities=cap.capabilities_json if cap else {},
        latencyHistory=list(meta.latency_history) if meta else [],
        connectionPhase=meta.connection_phase if meta else "configured",
        circuitState=meta.circuit_state if meta else "closed",
        replicaGroup=srv.replica_group,
        routingPriority=srv.routing_priority,
        maxConcurrency=srv.max_concurrency,
    )


def map_tool(tool: McpTool, srv: McpServer, schema_ver: ToolSchemaVersion | None) -> ToolOut:
    return ToolOut(
        id=str(tool.id),
        name=tool.name,
        namespacedId=tool.namespaced_id,
        serverId=str(tool.server_id),
        serverName=srv.name,
        namespace=srv.namespace,
        description=tool.description,
        operationType=tool.operation_type,  # type: ignore[arg-type]
        riskLevel=tool.risk_level,  # type: ignore[arg-type]
        requiresApproval=tool.requires_approval,
        requiredPermissions=list(tool.required_permissions or []),
        annotations=dict(tool.annotations or {}),
        inputSchema=dict(schema_ver.input_schema) if schema_ver else {"type": "object", "properties": {}},
        outputSchema=dict(schema_ver.output_schema) if schema_ver and schema_ver.output_schema else None,
        avgLatencyMs=tool.avg_latency_ms,
        totalCalls24h=tool.total_calls_24h,
        successRate=tool.success_rate,
        lastCalledAt=tool.last_called_at,
        tags=list(tool.tags or []),
        schemaDriftDetected=tool.schema_drift_detected,
    )


def map_execution(e: Execution) -> ExecutionOut:
    return ExecutionOut(
        id=str(e.id),
        requestId=e.request_id,
        correlationId=e.correlation_id,
        userId=str(e.user_id) if e.user_id else "system",
        userName=e.user_name,
        serverId=str(e.server_id) if e.server_id else "deleted-server",
        serverName=e.server_name_snapshot,
        toolId=str(e.tool_id) if e.tool_id else "deleted-tool",
        toolName=e.tool_name_snapshot,
        operationType=e.operation_type,  # type: ignore[arg-type]
        riskLevel=e.risk_level,  # type: ignore[arg-type]
        status=LIFECYCLE_TO_UI_STATUS.get(e.status, "error"),
        lifecycleStatus=e.status,
        policyDecision=e.policy_decision,
        durationMs=e.duration_ms,
        timestamp=e.created_at,
        sanitizedInput=dict(e.sanitized_input or {}),
        sanitizedOutput=dict(e.sanitized_output) if e.sanitized_output is not None else None,
        errorMessage=e.error_message,
        source=e.source,
    )


def map_approval(a: Approval) -> ApprovalOut:
    return ApprovalOut(
        id=str(a.id),
        executionId=str(a.execution_id) if a.execution_id else None,
        correlationId=a.correlation_id,
        requestedBy=a.requested_by,
        requestedByRole=a.requested_by_role,  # type: ignore[arg-type]
        serverId=str(a.server_id) if a.server_id else "",
        serverName=a.server_name,
        toolId=str(a.tool_id) if a.tool_id else "",
        toolName=a.tool_name,
        proposedAction=a.proposed_action,
        arguments=dict(a.arguments_json or {}),
        argumentsHash=a.arguments_hash,
        riskLevel=a.risk_level,  # type: ignore[arg-type]
        affectedResources=list(a.affected_resources or []),
        status=a.status,
        createdAt=a.created_at,
        expiresAt=a.expires_at,
        decidedBy=a.decided_by,
        decidedAt=a.decided_at,
        decisionReason=a.decision_reason,
        source=a.source,
    )


def map_policy(p: Policy) -> PolicyOut:
    cond = p.conditions_json or {}
    return PolicyOut(
        id=str(p.id),
        name=p.name,
        description=p.description,
        enabled=p.enabled,
        effect=p.effect,
        priority=p.priority,
        conditions=PolicyConditions(
            serverPattern=cond.get("serverPattern", "*"),
            toolPattern=cond.get("toolPattern", "*"),
            roles=cond.get("roles", ["developer"]),
            operationTypes=cond.get("operationTypes", ["read"]),
            riskLevels=cond.get("riskLevels", ["low"]),
        ),
        updatedAt=p.updated_at,
        updatedBy=p.updated_by,
    )


def map_security_event(ev: SecurityEvent) -> SecurityEventOut:
    return SecurityEventOut(
        id=str(ev.id),
        type=ev.event_type,
        severity=ev.severity,  # type: ignore[arg-type]
        title=ev.title,
        description=ev.description,
        actor=ev.actor,
        serverName=ev.server_name,
        toolName=ev.tool_name,
        timestamp=ev.occurred_at,
        correlationId=ev.correlation_id,
        actionTaken=ev.action_taken,
        metadata=dict(ev.metadata_json or {}),
    )


def map_audit_log(a: AuditLog) -> AuditLogOut:
    return AuditLogOut(
        id=str(a.id),
        timestamp=a.occurred_at,
        actor=a.actor,
        actorRole=a.actor_role,  # type: ignore[arg-type]
        action=a.action,
        resourceType=a.resource_type,
        resourceName=a.resource_name,
        outcome=a.outcome,
        correlationId=a.correlation_id,
        ipAddress=a.ip_address,
        details=dict(a.details_json or {}),
    )


def map_resource(r: McpResource, srv: McpServer) -> ResourceOut:
    return ResourceOut(
        id=str(r.id),
        uri=r.uri,
        name=r.name,
        description=r.description,
        mimeType=r.mime_type,
        serverId=str(r.server_id),
        serverName=srv.name,
        supportsSubscription=r.supports_subscription,
        subscribed=r.subscribed,
        sizeBytes=r.size_bytes,
        updatedAt=r.updated_at,
        previewContent=r.preview_content,
    )


def map_resource_template(rt: McpResourceTemplate, srv: McpServer) -> ResourceTemplateOut:
    return ResourceTemplateOut(
        id=str(rt.id),
        uriTemplate=rt.uri_template,
        name=rt.name,
        description=rt.description,
        mimeType=rt.mime_type,
        serverId=str(rt.server_id),
        serverName=srv.name,
    )


def map_prompt(p: McpPrompt, srv: McpServer) -> PromptOut:
    return PromptOut(
        id=str(p.id),
        name=p.name,
        description=p.description,
        serverId=str(p.server_id),
        serverName=srv.name,
        arguments=[PromptArgumentOut(**arg) for arg in (p.arguments_json or [])],
        templatePreview=p.template_preview,
    )


def map_protocol_message(m: ProtocolMessage, srv: McpServer) -> ProtocolMessageOut:
    return ProtocolMessageOut(
        id=str(m.id),
        jsonrpc="2.0",
        requestId=m.request_id,
        direction=m.direction,
        method=m.method,
        serverId=str(m.server_id),
        serverName=srv.name,
        transport=m.transport,  # type: ignore[arg-type]
        protocolVersion=m.protocol_version,
        durationMs=m.duration_ms,
        statusCode=m.status_code,
        timestamp=m.created_at,
        isWriteOperation=m.is_write_operation,
        requestPayload=dict(m.request_payload or {}),
        responsePayload=dict(m.response_payload or {}),
        errorObject=dict(m.error_object) if m.error_object else None,
    )


def map_workflow(w: Workflow) -> WorkflowOut:
    return WorkflowOut(
        id=str(w.id),
        name=w.name,
        description=w.description,
        status=w.status,
        version=w.current_version,
        updatedAt=w.updated_at,
        updatedBy=w.updated_by,
        nodes=list(w.nodes_json or []),
        edges=list(w.edges_json or []),
    )


def map_workflow_run(run: WorkflowRun, steps: list[WorkflowStepRun]) -> WorkflowRunOut:
    return WorkflowRunOut(
        id=str(run.id),
        workflowId=str(run.workflow_id),
        workflowName=run.workflow_name,
        version=run.version,
        status=run.status,
        startedAt=run.started_at,
        durationMs=run.duration_ms,
        triggeredBy=run.triggered_by,
        pendingApprovalId=str(run.pending_approval_id) if run.pending_approval_id else None,
        output=dict(run.output_json or {}),
        correlationId=run.correlation_id,
        errorMessage=run.error_message,
        steps=[
            WorkflowRunStepOut(
                nodeId=s.node_id,
                nodeLabel=s.node_label,
                kind=s.kind,
                status=s.status,
                durationMs=s.duration_ms,
                outputSummary=s.output_summary,
                executionId=str(s.execution_id) if s.execution_id else None,
                approvalId=str(s.approval_id) if s.approval_id else None,
                outputJson=dict(s.output_json or {}),
                attempt=s.attempt,
                errorMessage=s.error_message,
            )
            for s in steps
        ],
    )
