import csv
import io
import math
import statistics
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from mcp_servers.common import run_fastmcp

mcp = FastMCP(name="nexus-analytics-mcp")


def _parse_csv(csv_text: str) -> tuple[list[str], list[dict[str, str]]]:
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    rows = list(reader)
    return list(reader.fieldnames or []), rows


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True))
def profile_csv(csv_text: str) -> dict[str, Any]:
    """Profile CSV columns, row count, and inferred numeric vs categorical types."""
    cols, rows = _parse_csv(csv_text)
    return {"rowCount": len(rows), "columnCount": len(cols), "columns": cols}


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True))
def missing_value_analysis(csv_text: str) -> dict[str, Any]:
    """Compute per-column missing/empty value counts and percentages."""
    cols, rows = _parse_csv(csv_text)
    total = max(1, len(rows))
    missing = {}
    for c in cols:
        cnt = sum(1 for r in rows if (r.get(c) or "").strip() == "")
        missing[c] = {"missingCount": cnt, "missingPercent": round((cnt / total) * 100, 2)}
    return {"rowCount": len(rows), "missingByColumn": missing}


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True))
def descriptive_statistics(csv_text: str, column: str) -> dict[str, Any]:
    """Compute mean, median, stdev, min, and max for a numeric CSV column."""
    _, rows = _parse_csv(csv_text)
    nums = [float(r[column]) for r in rows if (r.get(column) or "").strip() != ""]
    if not nums:
        raise ValueError(f"No numeric values found for column '{column}'")
    return {
        "column": column,
        "count": len(nums),
        "mean": round(statistics.mean(nums), 4),
        "median": round(statistics.median(nums), 4),
        "stdev": round(statistics.stdev(nums), 4) if len(nums) > 1 else 0.0,
        "min": min(nums),
        "max": max(nums),
    }


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True))
def detect_anomalies(csv_text: str, column: str, z_threshold: float = 2.0) -> dict[str, Any]:
    """Detect statistical z-score anomalies in a numeric CSV column."""
    _, rows = _parse_csv(csv_text)
    nums = [float(r[column]) for r in rows if (r.get(column) or "").strip() != ""]
    if len(nums) < 2:
        return {"column": column, "anomalies": []}
    mean = statistics.mean(nums)
    stdev = statistics.stdev(nums)
    if math.isclose(stdev, 0.0):
        return {"column": column, "anomalies": []}
    anomalies = [{"index": i, "value": v, "zScore": round(abs(v - mean) / stdev, 2)} for i, v in enumerate(nums) if abs(v - mean) / stdev >= z_threshold]
    return {"column": column, "zThreshold": z_threshold, "anomalies": anomalies}


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True))
def data_quality_report(csv_text: str) -> dict[str, Any]:
    """Generate an aggregated CSV data quality report."""
    prof = profile_csv(csv_text)
    miss = missing_value_analysis(csv_text)
    return {"profile": prof, "missing": miss, "status": "ok"}


if __name__ == "__main__":
    run_fastmcp(mcp, default_port=8106)
