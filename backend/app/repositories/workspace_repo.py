import math
import re
import uuid
from typing import Any

from app.db.base import count_docs, find_many, find_one, insert_doc
from app.db.session import MongoDatabase
from app.models.execution import Execution, ExecutionEvent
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


def _ci_regex(search: str) -> dict[str, Any]:
    return {"$regex": re.escape(search.strip()), "$options": "i"}


class WorkspaceRepository:
    def __init__(self, db: MongoDatabase, workspace_id: uuid.UUID) -> None:
        self.db = db
        self.workspace_id = workspace_id

    async def list_servers(
        self,
        *,
        search: str | None = None,
        status: str | None = None,
        transport: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[tuple[McpServer, ServerConnectionMetadata | None, ServerCapability | None]], int]:
        flt: dict[str, Any] = {"workspace_id": self.workspace_id}
        if search:
            pat = _ci_regex(search)
            flt["$or"] = [{"name": pat}, {"namespace": pat}]
        if status and status != "all":
            flt["status"] = status
        if transport and transport != "all":
            flt["transport"] = transport

        total = await count_docs(self.db, McpServer, flt)
        total_pages = max(1, math.ceil(total / page_size))
        safe_page = min(max(1, page), total_pages)
        rows = await find_many(
            self.db,
            McpServer,
            flt,
            sort=[("created_at", -1)],
            skip=(safe_page - 1) * page_size,
            limit=page_size,
        )
        if not rows:
            return [], total

        srv_ids = [str(s.id) for s in rows]
        metas = {
            m.server_id: m
            for m in await find_many(self.db, ServerConnectionMetadata, {"server_id": {"$in": srv_ids}})
        }
        caps = {
            c.server_id: c
            for c in await find_many(self.db, ServerCapability, {"server_id": {"$in": srv_ids}})
        }
        return [(srv, metas.get(srv.id), caps.get(srv.id)) for srv in rows], total

    async def get_server(self, server_id: uuid.UUID) -> McpServer | None:
        return await find_one(self.db, McpServer, {"id": server_id, "workspace_id": self.workspace_id})

    async def get_server_by_namespace(self, namespace: str) -> McpServer | None:
        return await find_one(self.db, McpServer, {"workspace_id": self.workspace_id, "namespace": namespace})

    async def list_tools(
        self,
        *,
        search: str | None = None,
        server_id: uuid.UUID | None = None,
        risk_level: str | None = None,
        operation_type: str | None = None,
        sort_by: str = "calls",
    ) -> list[tuple[McpTool, McpServer, ToolSchemaVersion | None]]:
        flt: dict[str, Any] = {"workspace_id": self.workspace_id}
        if search:
            pat = _ci_regex(search)
            flt["$or"] = [{"name": pat}, {"namespaced_id": pat}, {"description": pat}]
        if server_id:
            flt["server_id"] = server_id
        if risk_level and risk_level != "all":
            flt["risk_level"] = risk_level
        if operation_type and operation_type != "all":
            flt["operation_type"] = operation_type

        if sort_by == "latency":
            sort_spec = [("avg_latency_ms", 1)]
        elif sort_by == "name":
            sort_spec = [("name", 1)]
        else:
            sort_spec = [("total_calls_24h", -1)]

        tools = await find_many(self.db, McpTool, flt, sort=sort_spec)
        if not tools:
            return []

        srv_ids = list({str(t.server_id) for t in tools})
        servers = {
            s.id: s
            for s in await find_many(self.db, McpServer, {"id": {"$in": srv_ids}, "workspace_id": self.workspace_id})
        }

        tool_ids = [str(t.id) for t in tools]
        schema_rows = await find_many(
            self.db,
            ToolSchemaVersion,
            {"tool_id": {"$in": tool_ids}},
            sort=[("version", -1)],
        )
        latest_schemas: dict[uuid.UUID, ToolSchemaVersion] = {}
        for sv in schema_rows:
            latest_schemas.setdefault(sv.tool_id, sv)

        enriched: list[tuple[McpTool, McpServer, ToolSchemaVersion | None]] = []
        for tool in tools:
            srv = servers.get(tool.server_id)
            if srv is None:
                continue
            enriched.append((tool, srv, latest_schemas.get(tool.id)))
        return enriched

    async def list_executions(
        self, *, search: str | None = None, status: str | None = None, page: int = 1, page_size: int = 10
    ) -> tuple[list[Execution], int]:
        flt: dict[str, Any] = {"workspace_id": self.workspace_id}
        if search:
            pat = _ci_regex(search)
            flt["$or"] = [
                {"tool_name_snapshot": pat},
                {"server_name_snapshot": pat},
                {"correlation_id": pat},
                {"request_id": pat},
            ]
        if status and status != "all":
            flt["status"] = status

        total = await count_docs(self.db, Execution, flt)
        total_pages = max(1, math.ceil(total / page_size))
        safe_page = min(max(1, page), total_pages)
        items = await find_many(
            self.db,
            Execution,
            flt,
            sort=[("created_at", -1)],
            skip=(safe_page - 1) * page_size,
            limit=page_size,
        )
        return items, total

    async def get_execution(self, execution_id: uuid.UUID) -> Execution | None:
        return await find_one(self.db, Execution, {"id": execution_id, "workspace_id": self.workspace_id})

    async def list_execution_events(self, execution_id: uuid.UUID) -> list[ExecutionEvent]:
        return await find_many(
            self.db,
            ExecutionEvent,
            {"execution_id": execution_id, "workspace_id": self.workspace_id},
            sort=[("occurred_at", 1)],
        )

    async def list_approvals(self, status: str | None = None) -> list[Approval]:
        flt: dict[str, Any] = {"workspace_id": self.workspace_id}
        if status and status != "all":
            flt["status"] = status
        return await find_many(self.db, Approval, flt, sort=[("created_at", -1)])

    async def list_policies(self) -> list[Policy]:
        return await find_many(self.db, Policy, {"workspace_id": self.workspace_id}, sort=[("priority", 1)])

    async def list_security_events(self) -> list[SecurityEvent]:
        return await find_many(
            self.db,
            SecurityEvent,
            {"workspace_id": self.workspace_id},
            sort=[("occurred_at", -1)],
            limit=50,
        )

    async def list_audit_logs(
        self,
        *,
        search: str | None = None,
        outcome: str | None = None,
        resource_type: str | None = None,
        page: int = 1,
        page_size: int = 15,
    ) -> tuple[list[AuditLog], int]:
        flt: dict[str, Any] = {"workspace_id": self.workspace_id}
        if search:
            pat = _ci_regex(search)
            flt["$or"] = [
                {"actor": pat},
                {"action": pat},
                {"resource_name": pat},
                {"correlation_id": pat},
            ]
        if outcome and outcome != "all":
            flt["outcome"] = outcome
        if resource_type and resource_type != "all":
            flt["resource_type"] = resource_type

        total = await count_docs(self.db, AuditLog, flt)
        total_pages = max(1, math.ceil(total / page_size))
        safe_page = min(max(1, page), total_pages)
        items = await find_many(
            self.db,
            AuditLog,
            flt,
            sort=[("occurred_at", -1)],
            skip=(safe_page - 1) * page_size,
            limit=page_size,
        )
        return items, total

    async def _server_map(self) -> dict[uuid.UUID, McpServer]:
        srvs = await find_many(self.db, McpServer, {"workspace_id": self.workspace_id})
        return {s.id: s for s in srvs}

    async def list_resources(
        self,
    ) -> tuple[list[tuple[McpResource, McpServer]], list[tuple[McpResourceTemplate, McpServer]]]:
        srv_map = await self._server_map()
        res_rows = await find_many(self.db, McpResource, {"workspace_id": self.workspace_id})
        tpl_rows = await find_many(self.db, McpResourceTemplate, {"workspace_id": self.workspace_id})
        return (
            [(r, srv_map[r.server_id]) for r in res_rows if r.server_id in srv_map],
            [(t, srv_map[t.server_id]) for t in tpl_rows if t.server_id in srv_map],
        )

    async def list_prompts(self) -> list[tuple[McpPrompt, McpServer]]:
        srv_map = await self._server_map()
        rows = await find_many(self.db, McpPrompt, {"workspace_id": self.workspace_id})
        return [(p, srv_map[p.server_id]) for p in rows if p.server_id in srv_map]

    async def list_protocol_messages(self, server_id: uuid.UUID | None = None) -> list[tuple[ProtocolMessage, McpServer]]:
        srv_map = await self._server_map()
        flt: dict[str, Any] = {"workspace_id": self.workspace_id}
        if server_id:
            flt["server_id"] = server_id
        msgs = await find_many(self.db, ProtocolMessage, flt, sort=[("created_at", -1)], limit=50)
        return [(m, srv_map[m.server_id]) for m in msgs if m.server_id in srv_map]

    async def list_workflows(self) -> tuple[list[Workflow], list[tuple[WorkflowRun, list[WorkflowStepRun]]]]:
        wfs = await find_many(self.db, Workflow, {"workspace_id": self.workspace_id}, sort=[("updated_at", -1)])
        runs = await find_many(
            self.db,
            WorkflowRun,
            {"workspace_id": self.workspace_id},
            sort=[("started_at", -1)],
            limit=25,
        )
        if not runs:
            return wfs, []

        run_ids = [str(r.id) for r in runs]
        all_steps = await find_many(self.db, WorkflowStepRun, {"workflow_run_id": {"$in": run_ids}})
        steps_by_run: dict[uuid.UUID, list[WorkflowStepRun]] = {}
        for st in all_steps:
            steps_by_run.setdefault(st.workflow_run_id, []).append(st)
        return wfs, [(run, steps_by_run.get(run.id, [])) for run in runs]

    async def record_audit(
        self,
        *,
        actor: str,
        actor_role: str,
        action: str,
        resource_type: str,
        resource_name: str,
        outcome: str = "success",
        correlation_id: str = "-",
        ip_address: str = "0.0.0.0",
        details: dict[str, Any] | None = None,
    ) -> AuditLog:
        entry = AuditLog(
            workspace_id=self.workspace_id,
            actor=actor,
            actor_role=actor_role,
            action=action,
            resource_type=resource_type,
            resource_name=resource_name,
            outcome=outcome,
            correlation_id=correlation_id,
            ip_address=ip_address,
            details_json=details or {},
        )
        await insert_doc(self.db, entry)
        return entry
