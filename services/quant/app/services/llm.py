"""Optional grounded Gemini helper shared by AI research services.

The deterministic engines always work without an API key. When
``GEMINI_API_KEY`` is configured, this helper asks Gemini to narrate or polish
strictly from a verified JSON facts payload. Any failure returns ``None`` so
callers fall back to their deterministic output.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Optional

import httpx

from app.core.auth import redact_secrets

logger = logging.getLogger(__name__)

GEMINI_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "gemini-2.0-flash:generateContent"
)


def call_gemini_grounded(
    *,
    api_key: str,
    system_instruction: str,
    payload: dict[str, Any],
    temperature: float = 0.1,
    timeout: float = 12.0,
    response_mime_type: Optional[str] = None,
) -> Optional[str]:
    """Call Gemini with a system instruction + JSON payload; return text or None."""
    key = (api_key or "").strip()
    if not key:
        return None

    generation_config: dict[str, Any] = {"temperature": temperature}
    if response_mime_type:
        generation_config["responseMimeType"] = response_mime_type

    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(
                GEMINI_ENDPOINT,
                headers={"x-goog-api-key": key},
                json={
                    "systemInstruction": {"parts": [{"text": system_instruction}]},
                    "contents": [
                        {
                            "role": "user",
                            "parts": [{"text": json.dumps(payload, indent=2)}],
                        }
                    ],
                    "generationConfig": generation_config,
                },
            )
        resp.raise_for_status()
        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            return None
        parts = ((candidates[0].get("content") or {}).get("parts")) or []
        text = "".join(
            str(part.get("text") or "") for part in parts if isinstance(part, dict)
        ).strip()
        return text or None
    except Exception as exc:  # noqa: BLE001 - network/HTTP/JSON failures degrade to None
        logger.warning(
            "Gemini call failed; falling back to deterministic output: %s",
            redact_secrets(str(exc)),
        )
        return None
