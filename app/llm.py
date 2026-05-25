"""Small OpenAI-compatible chat completions client used by the router."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from urllib import error, request


class LLMError(RuntimeError):
    """An LLM endpoint could not be used or returned an unusable response."""


@dataclass(frozen=True)
class LLMConfig:
    base_url: str
    api_key: str
    default_model: str
    director_model: str
    rules_model: str
    narration_model: str
    timeout: int = 120

    @classmethod
    def from_environment(cls) -> "LLMConfig":
        default_model = os.environ.get("LLM_MODEL", "gpt-4.1-mini")
        return cls(
            base_url=os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1"),
            api_key=os.environ.get("LLM_API_KEY", os.environ.get("OPENAI_API_KEY", "")),
            default_model=default_model,
            director_model=os.environ.get("DIRECTOR_MODEL", default_model),
            rules_model=os.environ.get("RULES_MODEL", default_model),
            narration_model=os.environ.get("NARRATION_MODEL", default_model),
            timeout=int(os.environ.get("LLM_TIMEOUT_SECONDS", "120")),
        )

    def model_for(self, agent: str) -> str:
        return getattr(self, f"{agent}_model")

    @property
    def chat_url(self) -> str:
        base = self.base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        return f"{base}/chat/completions"


class ChatCompletionsClient:
    def __init__(self, config: LLMConfig | None = None) -> None:
        self.config = config or LLMConfig.from_environment()

    def complete(self, agent: str, messages: list[dict[str, str]]) -> str:
        if not self.config.api_key:
            raise LLMError("No API key configured. Set LLM_API_KEY or OPENAI_API_KEY.")
        body = json.dumps(
            {
                "model": self.config.model_for(agent),
                "messages": messages,
                "temperature": 0,
            }
        ).encode("utf-8")
        req = request.Request(
            self.config.chat_url,
            data=body,
            headers={
                "Authorization": f"Bearer {self.config.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with request.urlopen(req, timeout=self.config.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise LLMError(f"LLM endpoint returned HTTP {exc.code}: {detail[:300]}") from exc
        except (error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise LLMError(f"LLM request failed: {exc}") from exc
        try:
            return payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("LLM endpoint response did not contain chat message content") from exc
