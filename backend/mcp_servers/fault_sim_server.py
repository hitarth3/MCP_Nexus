import asyncio
import os
from typing import Any

from mcp import types
from mcp.server.lowlevel import Server
from mcp.shared.exceptions import McpError

from mcp_servers.common import run_lowlevel_server

server = Server("nexus-fault-sim-mcp")

_SCHEMA_DRIFT_ACTIVE = os.getenv("NEXUS_SIM_SCHEMA_V2", "0") == "1"


def _build_tools() -> list[types.Tool]:
    mutable_schema = (
        {
            "type": "object",
            "properties": {"payload": {"type": "string"}, "v2_required_flag": {"type": "boolean"}},
            "required": ["payload", "v2_required_flag"],
        }
        if _SCHEMA_DRIFT_ACTIVE
        else {
            "type": "object",
            "properties": {"payload": {"type": "string"}},
            "required": ["payload"],
        }
    )

    return [
        types.Tool(
            name="echo",
            description="Safe echo tool returning text and structured output.",
            inputSchema={"type": "object", "properties": {"message": {"type": "string"}}, "required": ["message"]},
            annotations=types.ToolAnnotations(readOnlyHint=True, idempotentHint=True),
        ),
        types.Tool(
            name="structured_report",
            description="Returns validated structuredContent matching declared outputSchema.",
            inputSchema={"type": "object", "properties": {"topic": {"type": "string"}}, "required": ["topic"]},
            outputSchema={
                "type": "object",
                "properties": {"topic": {"type": "string"}, "status": {"type": "string"}, "score": {"type": "number"}},
                "required": ["topic", "status", "score"],
            },
            annotations=types.ToolAnnotations(readOnlyHint=True, idempotentHint=True),
        ),
        types.Tool(
            name="slow_operation",
            description="Deliberately slow tool for timeout and cancellation testing.",
            inputSchema={"type": "object", "properties": {"delay_seconds": {"type": "number", "default": 2.0}}},
            annotations=types.ToolAnnotations(readOnlyHint=True),
        ),
        types.Tool(
            name="controlled_failure",
            description="Simulates either a tool-level error or an MCP protocol error.",
            inputSchema={
                "type": "object",
                "properties": {"mode": {"type": "string", "enum": ["tool_error", "protocol_error"], "default": "tool_error"}},
            },
            annotations=types.ToolAnnotations(readOnlyHint=True),
        ),
        types.Tool(
            name="mutable_schema_tool",
            description="Simulates schema drift when toggled via toggle_schema_drift.",
            inputSchema=mutable_schema,
            annotations=types.ToolAnnotations(readOnlyHint=True),
        ),
        types.Tool(
            name="toggle_schema_drift",
            description="Toggle schema drift state on the fault simulation server.",
            inputSchema={"type": "object", "properties": {"enable_v2": {"type": "boolean", "default": True}}},
            annotations=types.ToolAnnotations(readOnlyHint=False),
        ),
    ]


@server.list_tools()
async def handle_list_tools(req: types.ListToolsRequest) -> types.ListToolsResult:
    all_tools = _build_tools()
    cursor = req.params.cursor if (req is not None and req.params is not None) else None
    if os.getenv("NEXUS_SIM_PAGINATE", "1") == "1":
        page_size = 3
        offset = int(cursor) if cursor else 0
        chunk = all_tools[offset : offset + page_size]
        next_c = str(offset + page_size) if offset + page_size < len(all_tools) else None
        return types.ListToolsResult(tools=chunk, nextCursor=next_c)
    return types.ListToolsResult(tools=all_tools)


@server.call_tool(validate_input=False)
async def handle_call_tool(name: str, arguments: dict[str, Any]) -> types.CallToolResult:
    global _SCHEMA_DRIFT_ACTIVE
    if name == "echo":
        msg = str(arguments.get("message", ""))
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"echo: {msg}")],
            structuredContent={"echo": msg},
            isError=False,
        )
    if name == "structured_report":
        topic = str(arguments.get("topic", "general"))
        payload = {"topic": topic, "status": "verified", "score": 99.5}
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"Report for {topic}: verified")],
            structuredContent=payload,
            isError=False,
        )
    if name == "slow_operation":
        delay = float(arguments.get("delay_seconds", 2.0))
        await asyncio.sleep(delay)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"Completed after {delay}s")],
            structuredContent={"sleptSeconds": delay},
            isError=False,
        )
    if name == "controlled_failure":
        mode = str(arguments.get("mode", "tool_error"))
        if mode == "protocol_error":
            raise McpError(types.ErrorData(code=-32099, message="Simulated MCP protocol failure"))
        return types.CallToolResult(
            content=[types.TextContent(type="text", text="Simulated controlled tool execution error")],
            isError=True,
        )
    if name == "toggle_schema_drift":
        _SCHEMA_DRIFT_ACTIVE = bool(arguments.get("enable_v2", True))
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"Schema drift active: {_SCHEMA_DRIFT_ACTIVE}")],
            structuredContent={"schemaV2Active": _SCHEMA_DRIFT_ACTIVE},
            isError=False,
        )
    if name == "mutable_schema_tool":
        return types.CallToolResult(
            content=[types.TextContent(type="text", text="mutable_schema_tool ok")],
            structuredContent={"v2": _SCHEMA_DRIFT_ACTIVE, "args": arguments},
            isError=False,
        )
    raise McpError(types.ErrorData(code=-32601, message=f"Unknown tool: {name}"))


@server.list_resources()
async def handle_list_resources() -> list[types.Resource]:
    return [
        types.Resource(
            uri="sim://fault-sim/status.json",  # type: ignore[arg-type]
            name="Fault Simulator Status",
            description="Current status of the fault simulation MCP server",
            mimeType="application/json",
        )
    ]


@server.read_resource()
async def handle_read_resource(uri: Any) -> str:
    if str(uri) == "sim://fault-sim/status.json":
        return f'{{"schemaV2": {str(_SCHEMA_DRIFT_ACTIVE).lower()}, "status": "ready"}}'
    raise McpError(types.ErrorData(code=-32002, message=f"Resource not found: {uri}"))


@server.list_prompts()
async def handle_list_prompts() -> list[types.Prompt]:
    return [
        types.Prompt(
            name="fault_test_prompt",
            description="Generate a fault injection verification checklist",
            arguments=[types.PromptArgument(name="target", description="Target subsystem", required=True)],
        )
    ]


@server.get_prompt()
async def handle_get_prompt(name: str, arguments: dict[str, str] | None) -> types.GetPromptResult:
    if name != "fault_test_prompt":
        raise McpError(types.ErrorData(code=-32602, message=f"Prompt not found: {name}"))
    target = (arguments or {}).get("target", "gateway")
    return types.GetPromptResult(
        description="Fault test checklist",
        messages=[
            types.PromptMessage(
                role="user",
                content=types.TextContent(type="text", text=f"Run timeout, cancellation, and schema drift checks against {target}."),
            )
        ],
    )


if __name__ == "__main__":
    run_lowlevel_server(server, default_port=8107)
