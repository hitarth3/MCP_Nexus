from typing import Any, Protocol


class RAGRetrieverInterface(Protocol):
    async def search_semantic(self, workspace_id: str, query: str, limit: int = 10) -> list[dict[str, Any]]: ...
