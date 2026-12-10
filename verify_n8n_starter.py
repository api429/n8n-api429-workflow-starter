#!/usr/bin/env python3
"""Offline validator for n8n + API429 workflow templates and packet guards.

Validates:
1. public/examples/api429-n8n-chat-completions.json and .en.json have active=False,
   zero hardcoded credentials/keys, POST https://gateway.api429.com/v1/chat/completions,
   httpHeaderAuth, and stream=False in jsonBody.
2. Deterministic token cost math for gemini-3.8-flash ($0.225/$1.125),
   gpt-6.1-sol ($0.60/$3.00), and claude-sonnet-5-5 ($0.60/$3.00).
3. Offline Retry-After header parsing and finish_reason == "stop" completion guard.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from email.utils import parsedate_to_datetime
import json
from pathlib import Path
import re
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[4]
RU_WORKFLOW_PATH = REPO_ROOT / "public/examples/api429-n8n-chat-completions.json"
EN_WORKFLOW_PATH = REPO_ROOT / "public/examples/api429-n8n-chat-completions.en.json"

EXPECTED_CHAT_COMPLETIONS_URL = "https://gateway.api429.com/v1/chat/completions"

N8N_MODEL_RATES_PER_1M_USD: dict[str, tuple[Decimal, Decimal]] = {
    "gemini-3.8-flash": (Decimal("0.225"), Decimal("1.125")),
    "gpt-6.1-sol": (Decimal("0.60"), Decimal("3.00")),
    "claude-sonnet-5-5": (Decimal("0.60"), Decimal("3.00")),
}

SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._-]{12,}", re.IGNORECASE),
)


def scan_for_secrets(obj: Any, path: str = "$") -> list[str]:
    """Recursively inspect JSON values for hardcoded keys or bearer tokens."""
    findings: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "credentials":
                findings.append(f"Embedded n8n credentials block found at {path}.{k}")
            findings.extend(scan_for_secrets(v, f"{path}.{k}"))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            findings.extend(scan_for_secrets(item, f"{path}[{idx}]"))
    elif isinstance(obj, str):
        for pat in SECRET_PATTERNS:
            if pat.search(obj):
                findings.append(f"Hardcoded secret pattern matched at {path}")
    return findings


def validate_n8n_workflow_payload(workflow: dict[str, Any], label: str) -> dict[str, Any]:
    """Validate an exported n8n workflow JSON object offline."""
    if not isinstance(workflow, dict):
        raise ValueError(f"{label}: workflow root must be a JSON object.")

    if workflow.get("active") is not False:
        raise ValueError(f"{label}: workflow 'active' must be False for safe import.")

    secret_hits = scan_for_secrets(workflow)
    if secret_hits:
        raise ValueError(f"{label}: {'; '.join(secret_hits)}")

    nodes = workflow.get("nodes")
    if not isinstance(nodes, list) or len(nodes) < 2:
        raise ValueError(f"{label}: workflow must contain at least 2 nodes.")

    http_nodes = [n for n in nodes if isinstance(n, dict) and n.get("type") == "n8n-nodes-base.httpRequest"]
    if len(http_nodes) != 1:
        raise ValueError(f"{label}: expected exactly 1 n8n-nodes-base.httpRequest node.")

    http_node = http_nodes[0]
    type_version = http_node.get("typeVersion")
    if not isinstance(type_version, (int, float)) or float(type_version) < 4.2:
        raise ValueError(f"{label}: httpRequest node typeVersion must be >= 4.2, got {type_version!r}.")

    params = http_node.get("parameters")
    if not isinstance(params, dict):
        raise ValueError(f"{label}: httpRequest parameters must be a JSON object.")

    if params.get("method") != "POST":
        raise ValueError(f"{label}: httpRequest method must be 'POST'.")
    if params.get("url") != EXPECTED_CHAT_COMPLETIONS_URL:
        raise ValueError(f"{label}: unexpected URL {params.get('url')!r}.")
    if params.get("authentication") != "genericCredentialType" or params.get("genericAuthType") != "httpHeaderAuth":
        raise ValueError(f"{label}: httpRequest must use genericCredentialType + httpHeaderAuth.")

    raw_json_body = params.get("jsonBody")
    if not isinstance(raw_json_body, str) or not raw_json_body.strip():
        raise ValueError(f"{label}: jsonBody must be a non-empty JSON string.")

    parsed_body = json.loads(raw_json_body)
    if not isinstance(parsed_body, dict):
        raise ValueError(f"{label}: parsed jsonBody must be a JSON object.")

    if parsed_body.get("stream") is not False:
        raise ValueError(f"{label}: jsonBody.stream must be False for deterministic single-JSON parsing.")

    model = parsed_body.get("model")
    if model not in N8N_MODEL_RATES_PER_1M_USD:
        raise ValueError(f"{label}: model {model!r} is not in verified n8n starter rates.")

    max_tokens = parsed_body.get("max_tokens")
    if not isinstance(max_tokens, int) or max_tokens <= 0:
        raise ValueError(f"{label}: jsonBody.max_tokens must be a positive integer.")

    messages = parsed_body.get("messages")
    if not isinstance(messages, list) or not messages:
        raise ValueError(f"{label}: jsonBody.messages must be a non-empty list.")

    return {
        "label": label,
        "active": workflow["active"],
        "url": params["url"],
        "auth": params["genericAuthType"],
        "model": model,
        "stream": parsed_body["stream"],
        "max_tokens": max_tokens,
    }


def parse_retry_after_seconds(header_value: str | None, now_utc: datetime | None = None) -> float:
    """Parse HTTP Retry-After header (delta-seconds or HTTP-date) into non-negative seconds."""
    if header_value is None:
        return 0.0
    cleaned = header_value.strip()
    if not cleaned:
        return 0.0
    if re.fullmatch(r"\d+(?:\.\d+)?", cleaned):
        return max(0.0, float(cleaned))
    try:
        target_dt = parsedate_to_datetime(cleaned)
    except (TypeError, ValueError):
        return 0.0
    if target_dt.tzinfo is None:
        target_dt = target_dt.replace(tzinfo=timezone.utc)
    ref_now = now_utc or datetime.now(timezone.utc)
    return max(0.0, float((target_dt - ref_now).total_seconds()))


def validate_chat_completion_packet(packet: dict[str, Any]) -> str:
    """Verify finish_reason == 'stop' and extract non-empty assistant content."""
    if not isinstance(packet, dict):
        raise ValueError("Packet must be a JSON object.")
    choices = packet.get("choices")
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        raise ValueError("Packet must contain a single choice object.")
    choice = choices[0]
    if choice.get("finish_reason") != "stop":
        raise ValueError(f"Expected finish_reason == 'stop', got {choice.get('finish_reason')!r}.")
    message = choice.get("message")
    if not isinstance(message, dict):
        raise ValueError("Choice message must be a JSON object.")
    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Choice message.content must be a non-empty string.")
    return content.strip()


def estimate_workflow_batch_cost_usd(model: str, input_tokens: int, output_tokens: int) -> str:
    """Calculate exact USD cost for an n8n batch at API429 published rates."""
    if model not in N8N_MODEL_RATES_PER_1M_USD:
        raise KeyError(f"Unknown model: {model}")
    if input_tokens < 0 or output_tokens < 0:
        raise ValueError("Token counts must be non-negative.")
    in_rate, out_rate = N8N_MODEL_RATES_PER_1M_USD[model]
    million = Decimal("1000000")
    total = (Decimal(input_tokens) * in_rate / million) + (Decimal(output_tokens) * out_rate / million)
    return f"{total.quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP):.4f}"


def run_offline_verification() -> dict[str, Any]:
    ru_data = json.loads(RU_WORKFLOW_PATH.read_text(encoding="utf-8"))
    en_data = json.loads(EN_WORKFLOW_PATH.read_text(encoding="utf-8"))

    ru_report = validate_n8n_workflow_payload(ru_data, "ru")
    en_report = validate_n8n_workflow_payload(en_data, "en")

    # Negative check: reject active=True or embedded credentials
    rejected_active = False
    try:
        validate_n8n_workflow_payload({**ru_data, "active": True}, "ru_active")
    except ValueError:
        rejected_active = True
    assert rejected_active, "Expected active=True workflow to be rejected"

    rejected_secret = False
    try:
        validate_n8n_workflow_payload({**ru_data, "leaked": "sk-" + "live_n8n_secret_123456"}, "ru_secret")
    except ValueError:
        rejected_secret = True
    assert rejected_secret, "Expected hardcoded secret in workflow to be rejected"

    # Packet validation check (finish_reason == "stop")
    valid_text = validate_chat_completion_packet(
        {
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": "API is a contract between software components."},
                }
            ]
        }
    )
    assert valid_text.startswith("API is a contract")

    rejected_truncated = False
    try:
        validate_chat_completion_packet(
            {
                "choices": [
                    {
                        "finish_reason": "length",
                        "message": {"role": "assistant", "content": "Truncated..."},
                    }
                ]
            }
        )
    except ValueError:
        rejected_truncated = True
    assert rejected_truncated, "Expected finish_reason != 'stop' to be rejected"

    # Retry-After check
    fixed_now = datetime(2026, 10, 25, 12, 0, 0, tzinfo=timezone.utc)
    assert parse_retry_after_seconds("12", fixed_now) == 12.0
    assert parse_retry_after_seconds("Sun, 25 Oct 2026 12:00:45 GMT", fixed_now) == 45.0

    # Rate math check
    flash_cost = estimate_workflow_batch_cost_usd("gemini-3.8-flash", 1_000_000, 1_000_000)
    gpt_cost = estimate_workflow_batch_cost_usd("gpt-6.1-sol", 1_000_000, 1_000_000)
    sonnet_cost = estimate_workflow_batch_cost_usd("claude-sonnet-5-5", 1_000_000, 1_000_000)
    assert flash_cost == "1.3500"
    assert gpt_cost == "3.6000"
    assert sonnet_cost == "3.6000"

    return {
        "ok": True,
        "workflows": {"ru": ru_report, "en": en_report},
        "rates_1m_in_1m_out_usd": {
            "gemini_3_8_flash": flash_cost,
            "gpt_6_1_sol": gpt_cost,
            "claude_sonnet_5_5": sonnet_cost,
        },
        "finish_reason_guard_verified": True,
        "retry_after_verified": True,
        "network_calls": 0,
    }


if __name__ == "__main__":
    report = run_offline_verification()
    print(json.dumps(report, indent=2, sort_keys=True))
