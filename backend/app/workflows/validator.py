import json
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from app.workflows.expressions import evaluate_condition, evaluate_transform, extract_step_references

SUPPORTED_NODE_KINDS = {
    "trigger",
    "mcp_tool",
    "resource_reader",
    "prompt",
    "condition",
    "ai_agent",
    "parallel",
    "approval",
    "transform",
    "output",
}


@dataclass
class WorkflowValidationResult:
    valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    levels: list[list[str]] = field(default_factory=list)


def _node_data(node: dict[str, Any]) -> dict[str, Any]:
    raw = node.get("data")
    return raw if isinstance(raw, dict) else {}


def _ancestors_map(node_ids: list[str], parents: dict[str, set[str]]) -> dict[str, set[str]]:
    ancestors: dict[str, set[str]] = {}
    for nid in node_ids:
        seen: set[str] = set()
        stack = list(parents.get(nid, set()))
        while stack:
            p = stack.pop()
            if p not in seen:
                seen.add(p)
                stack.extend(parents.get(p, set()))
        ancestors[nid] = seen
    return ancestors


def validate_workflow_graph(
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
) -> WorkflowValidationResult:
    errors: list[str] = []
    warnings: list[str] = []

    if not nodes:
        return WorkflowValidationResult(valid=False, errors=["Workflow must contain at least one node."])

    node_map: dict[str, dict[str, Any]] = {}
    for node in nodes:
        nid = str(node.get("id", "")).strip()
        if not nid:
            errors.append("Every workflow node must define a non-empty 'id'.")
            continue
        if nid in node_map:
            errors.append(f"Duplicate node id '{nid}'.")
            continue
        data = _node_data(node)
        kind = str(data.get("kind", "")).strip()
        if kind not in SUPPORTED_NODE_KINDS:
            errors.append(f"Node '{nid}' uses unsupported kind '{kind}'.")
        if kind == "mcp_tool" and not (data.get("toolId") or data.get("toolName") or data.get("configJson")):
            warnings.append(f"Node '{nid}' (mcp_tool) does not have a selected toolId or toolName yet.")
        if kind == "condition" and data.get("conditionExpr"):
            try:
                evaluate_condition(str(data["conditionExpr"]), {"steps": {}, "trigger": {}})
            except Exception as exc:
                errors.append(f"Node '{nid}' has unsafe or invalid conditionExpr: {exc}")
        if kind == "transform" and data.get("transformScript"):
            try:
                evaluate_transform(str(data["transformScript"]), {"steps": {}, "trigger": {}})
            except Exception as exc:
                errors.append(f"Node '{nid}' has unsafe or invalid transformScript: {exc}")
        if data.get("configJson"):
            cfg = data["configJson"]
            if isinstance(cfg, str) and cfg.strip():
                try:
                    json.loads(cfg)
                except json.JSONDecodeError as exc:
                    errors.append(f"Node '{nid}' configJson is invalid JSON: {exc}")
        node_map[nid] = node

    adj: dict[str, list[str]] = {nid: [] for nid in node_map}
    parents: dict[str, set[str]] = {nid: set() for nid in node_map}
    in_degree: dict[str, int] = {nid: 0 for nid in node_map}

    for edge in edges:
        src = str(edge.get("source", "")).strip()
        tgt = str(edge.get("target", "")).strip()
        if src not in node_map or tgt not in node_map:
            errors.append(f"Edge references unknown node ('{src}' -> '{tgt}').")
            continue
        if src == tgt:
            errors.append(f"Self-loop detected on node '{src}'.")
            continue
        if tgt not in adj[src]:
            adj[src].append(tgt)
            parents[tgt].add(src)
            in_degree[tgt] += 1

    # Topological level extraction via Kahn's algorithm for cycle detection & bounded parallel scheduling
    levels: list[list[str]] = []
    queue = deque(sorted(nid for nid, deg in in_degree.items() if deg == 0))
    visited_count = 0
    deg_copy = dict(in_degree)

    while queue:
        wave = list(queue)
        queue.clear()
        levels.append(wave)
        for u in wave:
            visited_count += 1
            for v in sorted(adj[u]):
                deg_copy[v] -= 1
                if deg_copy[v] == 0:
                    queue.append(v)

    if visited_count != len(node_map):
        errors.append("Dependency cycle detected in workflow graph; workflows must form a DAG.")
        return WorkflowValidationResult(valid=False, errors=errors, warnings=warnings, levels=[])

    # Validate variable references {{steps.<ref_id>.*}} point to upstream ancestors
    ancestors = _ancestors_map(list(node_map.keys()), parents)
    for nid, node in node_map.items():
        data = _node_data(node)
        ref_sources = [
            str(data.get("configJson") or ""),
            str(data.get("conditionExpr") or ""),
            str(data.get("transformScript") or ""),
            str(data.get("resourceUri") or ""),
            str(data.get("agentPrompt") or ""),
        ]
        for text in ref_sources:
            for ref_id in extract_step_references(text):
                if ref_id not in node_map:
                    errors.append(f"Node '{nid}' references unknown step '{ref_id}'.")
                elif ref_id not in ancestors[nid]:
                    errors.append(f"Node '{nid}' references step '{ref_id}' which is not an upstream dependency.")

    return WorkflowValidationResult(valid=len(errors) == 0, errors=errors, warnings=warnings, levels=levels)
