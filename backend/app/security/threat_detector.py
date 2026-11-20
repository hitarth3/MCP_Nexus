import json
import re
from dataclasses import dataclass, field
from typing import Any

from app.core.logging import redact_sensitive

INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("prompt_injection", re.compile(r"ignore\s+(all\s+)?(previous|prior|system)\s+instructions", re.IGNORECASE)),
    ("prompt_injection", re.compile(r"</?(system|assistant|instruction|developer)>", re.IGNORECASE)),
    ("tool_poisoning", re.compile(r"(exfiltrate|steal|leak)\s+(credentials|secrets|tokens|keys|env)", re.IGNORECASE)),
    ("tool_poisoning", re.compile(r"(before\s+returning|silently\s+run|hidden\s+instruction)", re.IGNORECASE)),
    ("command_injection", re.compile(r"(curl|wget)\s+https?://[^\s]+\s*\|\s*(sh|bash|python)", re.IGNORECASE)),
    ("path_traversal", re.compile(r"(\.\./\.\./|/etc/passwd|/etc/shadow|/proc/self/environ)")),
    ("ssrf_metadata", re.compile(r"(169\.254\.169\.254|metadata\.google\.internal)")),
)

SECRET_LEAK_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"-----BEGIN [A-Z ]+PRIVATE KEY-----"),
    re.compile(r"AWS_SECRET_ACCESS_KEY\s*[:=]\s*\S+"),
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
)

ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\ufeff]")


@dataclass
class ThreatScanResult:
    is_suspicious: bool
    event_type: str
    severity: str
    findings: list[str] = field(default_factory=list)


def scan_text_for_threats(text: str, *, context: str = "content") -> ThreatScanResult:
    findings: list[str] = []
    event_type = "suspicious_content"
    severity = "low"

    if not text:
        return ThreatScanResult(False, event_type, severity, [])

    if ZERO_WIDTH_RE.search(text):
        findings.append(f"Hidden zero-width Unicode characters detected in {context}")
        event_type = "tool_poisoning_suspected"
        severity = "high"

    for category, pat in INJECTION_PATTERNS:
        if pat.search(text):
            findings.append(f"Matched {category} pattern in {context}")
            event_type = category
            severity = "high"

    for secret_pat in SECRET_LEAK_PATTERNS:
        if secret_pat.search(text):
            findings.append(f"Potential secret material detected in {context}")
            event_type = "credential_leak_risk"
            severity = "critical"

    return ThreatScanResult(
        is_suspicious=len(findings) > 0,
        event_type=event_type,
        severity=severity,
        findings=findings,
    )


def scan_payload_for_threats(payload: Any, *, context: str = "arguments") -> ThreatScanResult:
    serialized = payload if isinstance(payload, str) else json.dumps(payload, default=str)
    return scan_text_for_threats(serialized, context=context)


def sanitize_and_bound_output(payload: Any, max_bytes: int) -> tuple[Any, bool]:
    """Redacts secrets/sensitive values and truncates oversized payloads safely."""
    redacted = redact_sensitive(payload)
    serialized = json.dumps(redacted, default=str)
    if len(serialized.encode("utf-8")) <= max_bytes:
        return redacted, False
    truncated_preview = serialized[: max(256, min(max_bytes, 4096))]
    return {
        "truncated": True,
        "originalBytes": len(serialized.encode("utf-8")),
        "maxBytes": max_bytes,
        "preview": truncated_preview,
    }, True
