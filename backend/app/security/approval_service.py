from datetime import UTC, datetime

from app.core.security import canonical_hash
from app.models.governance import Approval


def compute_execution_arguments_hash(
    *,
    server_id: str,
    tool_id: str,
    arguments: dict,
) -> str:
    return canonical_hash(
        {
            "server_id": server_id,
            "tool_id": tool_id,
            "arguments": arguments,
        }
    )


def verify_approval_for_execution(
    approval: Approval,
    *,
    server_id: str,
    tool_id: str,
    arguments: dict,
) -> tuple[bool, str]:
    now = datetime.now(UTC)
    if approval.status != "approved":
        return False, f"Approval status is '{approval.status}', expected 'approved'"
    if approval.consumed_at is not None:
        return False, "Approval has already been consumed and cannot be reused"
    expires_at = approval.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= now:
        return False, "Approval has expired"

    expected_hash = compute_execution_arguments_hash(
        server_id=server_id,
        tool_id=tool_id,
        arguments=arguments,
    )
    if approval.arguments_hash != expected_hash:
        return False, "Approval arguments hash mismatch: modified arguments require a new approval"

    return True, "ok"
