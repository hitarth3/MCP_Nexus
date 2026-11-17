from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.db.session import MongoDatabase


async def ensure_indexes(db: MongoDatabase) -> None:
    """Idempotently creates all MongoDB indexes and unique constraints."""
    # Identity & RBAC
    await db["organizations"].create_index("slug", unique=True, name="uq_organizations_slug")

    await db["workspaces"].create_index(
        [("organization_id", 1), ("slug", 1)], unique=True, name="uq_workspace_org_slug"
    )
    await db["workspaces"].create_index("organization_id", name="ix_workspaces_org")

    await db["users"].create_index("external_sub", unique=True, name="uq_users_external_sub")
    await db["users"].create_index("email", unique=True, name="uq_users_email")

    await db["roles"].create_index("name", unique=True, name="uq_roles_name")
    await db["permissions"].create_index("code", unique=True, name="uq_permissions_code")
    await db["role_permissions"].create_index(
        [("role_id", 1), ("permission_id", 1)], unique=True, name="uq_role_permission"
    )

    await db["memberships"].create_index(
        [("user_id", 1), ("workspace_id", 1)], unique=True, name="uq_membership_user_workspace"
    )
    await db["memberships"].create_index(
        [("organization_id", 1), ("workspace_id", 1)], name="ix_memberships_org_ws"
    )

    await db["api_clients"].create_index("client_id", unique=True, name="uq_api_clients_client_id")
    await db["api_clients"].create_index("workspace_id", name="ix_api_clients_ws")

    await db["google_oauth_clients"].create_index(
        "workspace_id", unique=True, name="uq_google_oauth_client_ws"
    )
    await db["atlassian_oauth_clients"].create_index(
        "workspace_id", unique=True, name="uq_atlassian_oauth_client_ws"
    )
    await db["user_oauth_connections"].create_index(
        [("workspace_id", 1), ("user_id", 1), ("provider", 1)],
        unique=True,
        name="uq_user_oauth_ws_user_provider",
    )

    # MCP Catalog & Connections
    await db["mcp_servers"].create_index(
        [("workspace_id", 1), ("namespace", 1)], unique=True, name="uq_mcp_server_ws_namespace"
    )
    await db["mcp_servers"].create_index(
        [("workspace_id", 1), ("status", 1)], name="ix_mcp_servers_ws_status"
    )
    await db["mcp_servers"].create_index("replica_group", name="ix_mcp_servers_replica_group")

    await db["server_credentials"].create_index(
        [("workspace_id", 1), ("reference_uri", 1)], unique=True, name="uq_cred_ws_ref"
    )
    await db["server_credentials"].create_index("server_id", name="ix_server_credentials_server")

    await db["server_connection_metadata"].create_index(
        "server_id", unique=True, name="uq_conn_meta_server_id"
    )
    await db["server_capabilities"].create_index(
        "server_id", unique=True, name="uq_server_cap_server_id"
    )

    await db["tools"].create_index(
        [("workspace_id", 1), ("namespaced_id", 1)], unique=True, name="uq_tool_ws_namespaced"
    )
    await db["tools"].create_index([("workspace_id", 1), ("server_id", 1)], name="ix_tools_ws_server")

    await db["tool_schema_versions"].create_index(
        [("tool_id", 1), ("version", 1)], unique=True, name="uq_tool_schema_version"
    )

    await db["resources"].create_index(
        [("workspace_id", 1), ("uri", 1)], unique=True, name="uq_resource_ws_uri"
    )
    await db["resources"].create_index("server_id", name="ix_resources_server")

    await db["resource_templates"].create_index(
        [("workspace_id", 1), ("server_id", 1)], name="ix_resource_templates_ws_srv"
    )

    await db["prompts"].create_index(
        [("server_id", 1), ("name", 1)], unique=True, name="uq_prompt_server_name"
    )
    await db["prompts"].create_index("workspace_id", name="ix_prompts_ws")

    await db["protocol_messages"].create_index(
        [("workspace_id", 1), ("server_id", 1), ("created_at", -1)], name="ix_protocol_msgs_ws_srv_ts"
    )

    # Executions
    await db["executions"].create_index(
        [("workspace_id", 1), ("idempotency_key", 1)],
        unique=True,
        partialFilterExpression={"idempotency_key": {"$type": "string"}},
        name="uq_exec_ws_idempotency",
    )
    await db["executions"].create_index(
        [("workspace_id", 1), ("status", 1), ("created_at", -1)],
        name="ix_executions_ws_status_created",
    )
    await db["executions"].create_index("request_id", name="ix_executions_req_id")
    await db["executions"].create_index("correlation_id", name="ix_executions_corr_id")

    await db["execution_events"].create_index(
        [("execution_id", 1), ("occurred_at", 1)], name="ix_exec_events_exec_ts"
    )
    await db["execution_events"].create_index("workspace_id", name="ix_exec_events_ws")

    # Governance & Audit
    await db["policies"].create_index([("workspace_id", 1), ("priority", 1)], name="ix_policies_ws_priority")
    await db["approvals"].create_index([("workspace_id", 1), ("status", 1)], name="ix_approvals_ws_status")
    await db["approvals"].create_index("execution_id", name="ix_approvals_exec")
    await db["approvals"].create_index("correlation_id", name="ix_approvals_corr")

    await db["security_events"].create_index(
        [("workspace_id", 1), ("occurred_at", -1)], name="ix_sec_events_ws_ts"
    )
    await db["audit_logs"].create_index(
        [("workspace_id", 1), ("occurred_at", -1)], name="ix_audit_ws_ts"
    )
    await db["audit_logs"].create_index("correlation_id", name="ix_audit_corr")

    # Workflows
    await db["workflows"].create_index([("workspace_id", 1), ("updated_at", -1)], name="ix_workflows_ws_upd")
    await db["workflow_versions"].create_index(
        [("workflow_id", 1), ("version", 1)], unique=True, name="uq_wf_version"
    )
    await db["workflow_runs"].create_index(
        [("workspace_id", 1), ("workflow_id", 1), ("started_at", -1)], name="ix_wf_runs_ws_wf_ts"
    )
    await db["workflow_step_runs"].create_index("workflow_run_id", name="ix_wf_step_runs_run")

    # Orchestration & Settings
    await db["conversations"].create_index(
        [("workspace_id", 1), ("updated_at", -1)], name="ix_conversations_ws_upd"
    )
    await db["messages"].create_index([("conversation_id", 1), ("created_at", 1)], name="ix_messages_conv_ts")
    await db["agent_runs"].create_index(
        [("workspace_id", 1), ("conversation_id", 1), ("created_at", -1)], name="ix_agent_runs_ws_conv_ts"
    )
    await db["agent_checkpoints"].create_index(
        [("workspace_id", 1), ("agent_run_id", 1), ("created_at", -1)], name="ix_agent_ckpts_ws_run_ts"
    )
    await db["agent_checkpoints"].create_index("thread_id", name="ix_agent_ckpts_thread")

    await db["model_provider_configs"].create_index(
        [("workspace_id", 1), ("name", 1)], unique=True, name="uq_model_provider_ws_name"
    )
    await db["notifications"].create_index([("workspace_id", 1), ("created_at", -1)], name="ix_notifications_ws_ts")
    await db["application_settings"].create_index(
        [("workspace_id", 1), ("setting_key", 1)], unique=True, name="uq_app_setting_ws_key"
    )
