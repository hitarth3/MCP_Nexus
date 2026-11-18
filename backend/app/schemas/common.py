from typing import Generic, Literal, TypeVar

from pydantic import BaseModel

T = TypeVar("T")

UserRole = Literal["administrator", "developer", "operator", "viewer"]
RiskLevel = Literal["low", "medium", "high", "critical"]
OperationType = Literal["read", "write", "destructive"]
TimeRange = Literal["1h", "6h", "24h", "7d", "30d"]
TransportType = Literal["stdio", "streamable_http"]
ServerStatus = Literal["healthy", "degraded", "disconnected", "connecting", "disabled"]
ExecutionLifecycleStatus = Literal[
    "queued",
    "validating",
    "awaiting_approval",
    "running",
    "succeeded",
    "failed",
    "cancelled",
    "timed_out",
]


class PaginatedResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    pageSize: int
    totalPages: int
