import ast
import json
import re
from typing import Any

_TEMPLATE_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_.\-\[\]]+)\s*\}\}")
_WHOLE_TEMPLATE_RE = re.compile(r"^\{\{\s*([a-zA-Z0-9_.\-\[\]]+)\s*\}\}$")

_SAFE_BUILTINS: dict[str, Any] = {
    "len": len,
    "int": int,
    "float": float,
    "str": str,
    "bool": bool,
    "any": any,
    "all": all,
    "min": min,
    "max": max,
    "round": round,
}


def extract_step_references(text: str) -> list[str]:
    """Extracts referenced node IDs from {{steps.<node_id>.*}} expressions."""
    refs: list[str] = []
    for match in _TEMPLATE_RE.finditer(text or ""):
        path = match.group(1)
        if path.startswith("steps."):
            parts = path.split(".")
            if len(parts) >= 2:
                refs.append(parts[1])
    return refs


def resolve_path(context: dict[str, Any], path: str) -> Any:
    """Safely walks dot/bracket paths inside workflow context without attribute leaks."""
    cur: Any = context
    for segment in path.split("."):
        if segment.startswith("_"):
            raise ValueError(f"Forbidden private path segment: {segment}")
        if isinstance(cur, dict):
            if segment not in cur:
                return None
            cur = cur[segment]
        elif isinstance(cur, list) and segment.isdigit():
            idx = int(segment)
            cur = cur[idx] if 0 <= idx < len(cur) else None
        else:
            return None
    return cur


def resolve_templates(value: Any, context: dict[str, Any]) -> Any:
    """Recursively resolves {{steps.<id>.*}} and {{trigger.*}} placeholders cleanly."""
    if isinstance(value, str):
        whole = _WHOLE_TEMPLATE_RE.match(value.strip())
        if whole:
            resolved = resolve_path(context, whole.group(1))
            return resolved
        return _TEMPLATE_RE.sub(lambda m: str(resolve_path(context, m.group(1)) or ""), value)
    if isinstance(value, list):
        return [resolve_templates(item, context) for item in value]
    if isinstance(value, dict):
        return {str(k): resolve_templates(v, context) for k, v in value.items()}
    return value


class SafeAstEvaluator(ast.NodeVisitor):
    """Deterministic expression evaluator over an allowlisted AST subset (no eval/exec)."""

    def __init__(self, context: dict[str, Any]) -> None:
        self.context = context

    def evaluate(self, expr: str) -> Any:
        tree = ast.parse(expr.strip(), mode="eval")
        return self.visit(tree.body)

    def visit_Constant(self, node: ast.Constant) -> Any:
        return node.value

    def visit_List(self, node: ast.List) -> list[Any]:
        return [self.visit(elt) for elt in node.elts]

    def visit_Tuple(self, node: ast.Tuple) -> tuple[Any, ...]:
        return tuple(self.visit(elt) for elt in node.elts)

    def visit_Dict(self, node: ast.Dict) -> dict[Any, Any]:
        return {
            (self.visit(k) if k is not None else ""): self.visit(v)
            for k, v in zip(node.keys, node.values, strict=True)
        }

    def visit_Name(self, node: ast.Name) -> Any:
        if node.id.startswith("_"):
            raise ValueError(f"Disallowed identifier: {node.id}")
        if node.id == "true":
            return True
        if node.id == "false":
            return False
        if node.id == "null":
            return None
        if node.id in self.context:
            return self.context[node.id]
        if node.id in _SAFE_BUILTINS:
            return _SAFE_BUILTINS[node.id]
        return None

    def visit_Attribute(self, node: ast.Attribute) -> Any:
        if node.attr.startswith("_"):
            raise ValueError(f"Disallowed attribute access: {node.attr}")
        base = self.visit(node.value)
        if isinstance(base, dict):
            return base.get(node.attr)
        raise ValueError(f"Attribute lookup unsupported on {type(base).__name__}")

    def visit_Subscript(self, node: ast.Subscript) -> Any:
        base = self.visit(node.value)
        key = self.visit(node.slice)
        if isinstance(base, dict):
            return base.get(key)
        if isinstance(base, list | tuple | str) and isinstance(key, int):
            return base[key]
        return None

    def visit_UnaryOp(self, node: ast.UnaryOp) -> Any:
        operand = self.visit(node.operand)
        if isinstance(node.op, ast.Not):
            return not operand
        if isinstance(node.op, ast.USub):
            return -operand
        if isinstance(node.op, ast.UAdd):
            return +operand
        raise ValueError(f"Disallowed unary operator: {type(node.op).__name__}")

    def visit_BinOp(self, node: ast.BinOp) -> Any:
        left = self.visit(node.left)
        right = self.visit(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        if isinstance(node.op, ast.Mod):
            return left % right
        raise ValueError(f"Disallowed binary operator: {type(node.op).__name__}")

    def visit_BoolOp(self, node: ast.BoolOp) -> Any:
        if isinstance(node.op, ast.And):
            res: Any = True
            for val in node.values:
                res = self.visit(val)
                if not res:
                    return False
            return bool(res)
        if isinstance(node.op, ast.Or):
            for val in node.values:
                res = self.visit(val)
                if res:
                    return True
            return False
        raise ValueError(f"Disallowed bool op: {type(node.op).__name__}")

    def visit_Compare(self, node: ast.Compare) -> bool:
        left = self.visit(node.left)
        for op, comparator in zip(node.ops, node.comparators, strict=True):
            right = self.visit(comparator)
            ok = False
            if isinstance(op, ast.Eq):
                ok = bool(left == right)
            elif isinstance(op, ast.NotEq):
                ok = bool(left != right)
            elif isinstance(op, ast.Lt):
                ok = bool(left < right)
            elif isinstance(op, ast.LtE):
                ok = bool(left <= right)
            elif isinstance(op, ast.Gt):
                ok = bool(left > right)
            elif isinstance(op, ast.GtE):
                ok = bool(left >= right)
            elif isinstance(op, ast.In):
                ok = bool(left in right) if right is not None else False
            elif isinstance(op, ast.NotIn):
                ok = bool(left not in right) if right is not None else True
            else:
                raise ValueError(f"Disallowed comparison operator: {type(op).__name__}")
            if not ok:
                return False
            left = right
        return True

    def visit_Call(self, node: ast.Call) -> Any:
        if not isinstance(node.func, ast.Name) or node.func.id not in _SAFE_BUILTINS:
            raise ValueError("Only allowlisted pure helper functions may be called in workflow expressions")
        if node.keywords:
            raise ValueError("Keyword arguments are not supported in workflow expressions")
        fn = _SAFE_BUILTINS[node.func.id]
        args = [self.visit(a) for a in node.args]
        return fn(*args)

    def generic_visit(self, node: ast.AST) -> Any:
        raise ValueError(f"Disallowed AST syntax in workflow expression: {type(node).__name__}")


def _normalize_curly_vars(expr: str) -> str:
    return _TEMPLATE_RE.sub(lambda m: m.group(1), expr)


def evaluate_condition(expr: str | None, context: dict[str, Any]) -> bool:
    if not expr or not expr.strip():
        return True
    normalized = _normalize_curly_vars(expr.strip())
    return bool(SafeAstEvaluator(context).evaluate(normalized))


def evaluate_transform(script: str | None, context: dict[str, Any]) -> dict[str, Any]:
    if not script or not script.strip():
        return {"steps": context.get("steps", {}), "trigger": context.get("trigger", {})}
    raw = script.strip()
    try:
        loaded = json.loads(raw)
        if isinstance(loaded, dict):
            resolved = resolve_templates(loaded, context)
            return resolved if isinstance(resolved, dict) else {"value": resolved}
    except json.JSONDecodeError:
        pass
    normalized = _normalize_curly_vars(raw)
    result = SafeAstEvaluator(context).evaluate(normalized)
    if isinstance(result, dict):
        return result
    return {"transformed": result}
