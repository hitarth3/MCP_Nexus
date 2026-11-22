from dataclasses import dataclass
from typing import Any, Protocol


@dataclass
class ConnectionTestResult:
    reachable: bool
    latency_ms: int | None
    protocol_version: str
    message: str
    is_mock_adapter: bool = True


@dataclass
class DiscoveryResult:
    capabilities: dict[str, Any]
    tools: list[dict[str, Any]]
    resources: list[dict[str, Any]]
    prompts: list[dict[str, Any]]
    is_mock_adapter: bool = True


@dataclass
class ToolInvocationResult:
    success: bool
    output: dict[str, Any] | None
    error_message: str | None
    duration_ms: int
    is_mock_adapter: bool = True


class MCPClientManager(Protocol):
    async def connect(self, server_id: str, config: dict[str, Any]) -> ConnectionTestResult: ...
    async def disconnect(self, server_id: str) -> None: ...
    async def test_connection(self, server_id: str, config: dict[str, Any]) -> ConnectionTestResult: ...
    async def health_check(self, server_id: str, config: dict[str, Any]) -> ConnectionTestResult: ...


class MCPServerRegistry(Protocol):
    async def list_templates(self) -> list[dict[str, Any]]: ...


class ToolDiscoveryService(Protocol):
    async def sync_capabilities(self, server_id: str, config: dict[str, Any]) -> DiscoveryResult: ...


class ToolExecutionService(Protocol):
    async def invoke_tool(
        self, server_id: str, tool_name: str, arguments: dict[str, Any], timeout_ms: int
    ) -> ToolInvocationResult: ...


class ResourceService(Protocol):
    async def read_resource(self, server_id: str, uri: str) -> dict[str, Any]: ...


class PromptService(Protocol):
    async def render_prompt(self, template_preview: str, arguments: dict[str, str], meta: list[dict[str, Any]]) -> str: ...


class MCPGateway(Protocol):
    clients: MCPClientManager
    registry: MCPServerRegistry
    discovery: ToolDiscoveryService
    execution: ToolExecutionService
    resources: ResourceService
    prompts: PromptService

    async def send_inspector_rpc(
        self, server_id: str, method: str, params: dict[str, Any], protocol_version: str
    ) -> dict[str, Any]: ...
