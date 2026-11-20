from dataclasses import dataclass
from fnmatch import fnmatch
from typing import Any

from app.models.governance import Policy


@dataclass
class PolicyDecisionResult:
    decision: str  # allow | deny | require_approval
    matched_policy: Policy | None


def _matches_pattern(value: str, pattern_expr: str) -> bool:
    patterns = [p.strip() for p in pattern_expr.split("|") if p.strip()]
    if not patterns:
        return True
    return any(fnmatch(value, pat) for pat in patterns)


def evaluate_policies(
    policies: list[Policy],
    *,
    role: str,
    operation_type: str,
    risk_level: str,
    server_namespace: str,
    tool_name: str,
    tool_requires_approval: bool = False,
) -> PolicyDecisionResult:
    ordered = sorted((p for p in policies if p.enabled), key=lambda p: p.priority)
    for pol in ordered:
        cond: dict[str, Any] = pol.conditions_json or {}
        roles = cond.get("roles", [])
        ops = cond.get("operationTypes", [])
        risks = cond.get("riskLevels", [])
        srv_pat = str(cond.get("serverPattern", "*"))
        tool_pat = str(cond.get("toolPattern", "*"))

        if roles and role not in roles:
            continue
        if ops and operation_type not in ops:
            continue
        if risks and risk_level not in risks:
            continue
        if not _matches_pattern(server_namespace, srv_pat):
            continue
        if not _matches_pattern(tool_name, tool_pat):
            continue
        return PolicyDecisionResult(decision=pol.effect, matched_policy=pol)

    # Safe deterministic fallback
    if role == "viewer" and operation_type != "read":
        return PolicyDecisionResult(decision="deny", matched_policy=None)
    if tool_requires_approval or operation_type == "destructive":
        return PolicyDecisionResult(decision="require_approval", matched_policy=None)
    return PolicyDecisionResult(decision="allow", matched_policy=None)
