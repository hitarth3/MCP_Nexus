from dataclasses import dataclass
from typing import Any

from app.models.governance import Policy
from app.models.mcp import McpServer, McpTool
from app.security.policy_engine import evaluate_policies
from app.security.rbac import Principal
from app.security.threat_detector import ThreatScanResult, scan_payload_for_threats, scan_text_for_threats


@dataclass
class FirewallDecision:
    decision: str  # allow | deny | require_approval
    reason: str
    effective_operation_type: str
    effective_risk_level: str
    threat_scan: ThreatScanResult
    matched_policy: Policy | None = None


def resolve_effective_operation(tool: McpTool) -> tuple[str, str, bool]:
    """Treats annotations as advisory only: validates actual tool operation/name semantics independently."""
    op = tool.operation_type
    risk = tool.risk_level
    requires_approval = bool(tool.requires_approval)
    lower_name = tool.name.lower()
    lower_desc = tool.description.lower()

    # Override overly optimistic readOnlyHint annotations if tool name/description mutates or deletes state
    if any(k in lower_name for k in ("delete", "drop", "destroy", "restart", "merge", "wipe", "truncate")):
        op = "destructive"
        risk = "high" if risk in ("low", "medium") else risk
        requires_approval = True
    elif op == "read" and any(k in lower_name for k in ("write", "patch", "update", "create", "post", "insert", "upsert")):
        op = "write"
        if risk == "low":
            risk = "medium"

    if op == "read" and tool.annotations.get("readOnlyHint") is True and any(
        w in lower_desc for w in ("mutates", "deletes", "overwrites", "drops table", "restarts deployment")
    ):
        op = "write"
        risk = "high"
        requires_approval = True

    return op, risk, requires_approval


class MCPFirewall:
    """Centralized pre-dispatch enforcement firewall for dashboard, workflow, agent, and downstream gateway calls."""

    def inspect_and_authorize(
        self,
        *,
        principal: Principal,
        server: McpServer,
        tool: McpTool,
        arguments: dict[str, Any],
        policies: list[Policy],
        source: str,
    ) -> FirewallDecision:
        # 1. Workspace & server availability checks
        if str(server.workspace_id) != principal.workspace_id:
            scan = ThreatScanResult(True, "cross_workspace_violation", "critical", ["Workspace mismatch"])
            return FirewallDecision("deny", "Workspace boundary violation blocked by MCP Firewall.", tool.operation_type, "critical", scan)

        if not server.enabled:
            scan = ThreatScanResult(False, "disabled_server", "medium", [])
            return FirewallDecision("deny", f"MCP server '{server.name}' is disabled.", tool.operation_type, tool.risk_level, scan)

        eff_op, eff_risk, eff_requires_approval = resolve_effective_operation(tool)

        # 2. Required RBAC permission check based on effective operation (even if annotations claimed readOnly)
        needed_perm = "tools:execute_write" if eff_op in ("write", "destructive") else "tools:execute_read"
        if needed_perm not in principal.permissions:
            scan = ThreatScanResult(False, "rbac_denied", "medium", [])
            return FirewallDecision(
                "deny",
                f"Role '{principal.role}' lacks required permission '{needed_perm}' for '{tool.namespaced_id}'.",
                eff_op,
                eff_risk,
                scan,
            )

        # 3. Threat protection: scan tool description AND incoming arguments for poisoning / injection / traversal / SSRF
        desc_scan = scan_text_for_threats(tool.description, context="tool_description")
        arg_scan = scan_payload_for_threats(arguments, context="tool_arguments")
        combined_findings = [*desc_scan.findings, *arg_scan.findings]
        if combined_findings:
            event_type = arg_scan.event_type if arg_scan.is_suspicious else desc_scan.event_type
            severity = "critical" if "critical" in (desc_scan.severity, arg_scan.severity) else "high"
            combined = ThreatScanResult(True, event_type, severity, combined_findings)
            return FirewallDecision(
                "deny",
                f"Blocked by MCP Threat Protection ({event_type}): {'; '.join(combined_findings)}",
                eff_op,
                "critical",
                combined,
            )

        # 4. Schema-drift quarantine: changed or untrusted community definitions require explicit approval or denial
        if tool.schema_drift_detected:
            drift_scan = ThreatScanResult(
                True,
                "schema_drift_quarantine",
                "high",
                [f"Tool '{tool.namespaced_id}' has unacknowledged schema or description drift"],
            )
            if server.trust_level in ("community", "untrusted"):
                return FirewallDecision(
                    "deny",
                    f"Tool '{tool.namespaced_id}' on untrusted server '{server.name}' is quarantined after schema drift.",
                    eff_op,
                    "high",
                    drift_scan,
                )
            eff_requires_approval = True

        # 5. Deterministic PolicyEngine evaluation (admins cannot skip explicit deny or drift/approval gates)
        policy_res = evaluate_policies(
            policies,
            role=principal.role,
            operation_type=eff_op,
            risk_level=eff_risk,
            server_namespace=server.namespace,
            tool_name=tool.name,
            tool_requires_approval=eff_requires_approval,
        )

        # Untrusted servers cannot auto-allow write/destructive operations without policy approval
        if server.trust_level in ("community", "untrusted") and eff_op in ("write", "destructive"):
            if policy_res.decision == "allow":
                return FirewallDecision(
                    "require_approval",
                    f"Community/untrusted server '{server.name}' requires approval for write operations ({source}).",
                    eff_op,
                    eff_risk,
                    ThreatScanResult(False, "untrusted_write", "medium", []),
                    policy_res.matched_policy,
                )

        matched_name = policy_res.matched_policy.name if policy_res.matched_policy else "default_policy"
        reason = (
            f"Firewall decision '{policy_res.decision}' via {matched_name}"
            if not tool.schema_drift_detected
            else f"Schema-drifted tool requires approval ({matched_name})"
        )
        return FirewallDecision(
            decision=policy_res.decision,
            reason=reason,
            effective_operation_type=eff_op,
            effective_risk_level=eff_risk,
            threat_scan=ThreatScanResult(False, "clean", "low", []),
            matched_policy=policy_res.matched_policy,
        )


mcp_firewall = MCPFirewall()
