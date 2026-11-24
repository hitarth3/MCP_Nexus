import os
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from mcp_servers.common import run_fastmcp

mcp = FastMCP(name="nexus-filesystem-mcp")


def _approved_root() -> Path:
    root = Path(os.getenv("NEXUS_FS_ROOT", "/tmp/mcp_nexus_sandbox")).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _safe_resolve(relative_path: str) -> Path:
    root = _approved_root()
    candidate = (root / relative_path).resolve(strict=False)
    if candidate != root and root not in candidate.parents:
        raise ValueError(f"Path traversal / symlink escape blocked: '{relative_path}' resolves outside '{root}'")
    return candidate


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True))
def list_directory(relative_path: str = ".") -> dict[str, Any]:
    """List files and subdirectories inside the approved sandbox root."""
    target = _safe_resolve(relative_path)
    if not target.is_dir():
        raise ValueError(f"Not a directory: {relative_path}")
    entries = sorted(
        [{"name": p.name, "isDir": p.is_dir(), "sizeBytes": p.stat().st_size if p.is_file() else None} for p in target.iterdir()],
        key=lambda x: str(x["name"]),
    )
    return {"root": str(_approved_root()), "path": relative_path, "entries": entries}


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True))
def read_file(relative_path: str) -> dict[str, Any]:
    """Read a UTF-8 file inside the approved sandbox root with symlink protection."""
    target = _safe_resolve(relative_path)
    if not target.is_file():
        raise ValueError(f"File not found: {relative_path}")
    content = target.read_text(encoding="utf-8")[:65536]
    return {"path": relative_path, "bytes": len(content.encode("utf-8")), "content": content}


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True))
def search_files(query: str, relative_path: str = ".") -> dict[str, Any]:
    """Search file names and text contents within the approved sandbox."""
    root = _safe_resolve(relative_path)
    matches: list[dict[str, str]] = []
    for p in root.rglob("*"):
        if p.is_symlink() or not p.is_file():
            continue
        _safe_resolve(str(p.relative_to(_approved_root())))
        if query.lower() in p.name.lower():
            matches.append({"path": str(p.relative_to(_approved_root())), "match": "filename"})
        elif p.stat().st_size <= 131_072:
            txt = p.read_text(encoding="utf-8", errors="ignore")
            if query.lower() in txt.lower():
                matches.append({"path": str(p.relative_to(_approved_root())), "match": "content"})
    return {"query": query, "matches": matches[:50]}


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False))
def write_file(relative_path: str, content: str) -> dict[str, Any]:
    """Write a file strictly inside the approved sandbox root."""
    target = _safe_resolve(relative_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return {"written": True, "path": relative_path, "bytes": len(content.encode("utf-8"))}


@mcp.resource("file:///sandbox/README.md", mime_type="text/markdown")
def sandbox_readme() -> str:
    return f"# Approved Filesystem Sandbox\nRoot: `{_approved_root()}`\nSymlink escape and `..` traversal are blocked."


if __name__ == "__main__":
    run_fastmcp(mcp, default_port=8103)
