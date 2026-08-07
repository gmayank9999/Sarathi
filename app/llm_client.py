"""
llm_client.py — Provider-agnostic LLM wrapper.

This is the ONLY file that talks to Groq (or any LLM provider).
To swap providers on hackathon day, change only this file.

Usage:
    from app.llm_client import LLMClient
    llm = LLMClient()
    result = llm.complete(system_prompt="...", user_prompt="...")
"""
from __future__ import annotations

import json
import re
import time
from typing import Any

from groq import Groq

from app.config import GROQ_API_KEY, GROQ_MODEL


class LLMError(Exception):
    """Raised when the LLM returns unparseable output after retries."""
    pass


class LLMClient:
    def __init__(self, provider: str = "groq"):
        self.provider = provider
        if provider == "groq":
            self._client = Groq(api_key=GROQ_API_KEY)
            self._model = GROQ_MODEL
        else:
            raise ValueError(f"Unknown provider: {provider!r}. Supported: 'groq'")

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        json_mode: bool = True,
        max_retries: int = 2,
    ) -> dict[str, Any]:
        """
        Send a completion request to the LLM.

        When json_mode=True:
        - Instructs the model to return ONLY valid JSON (no prose, no fences).
        - Defensively strips ```json fences before parsing.
        - Retries once with a stricter reminder on parse failure.

        Returns parsed dict. Raises LLMError after all retries are exhausted.
        """
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        if json_mode:
            messages[0]["content"] += (
                "\n\nIMPORTANT: Respond with ONLY valid JSON. "
                "No markdown fences, no prose, no explanation. Pure JSON only."
            )

        last_error: Exception | None = None

        for attempt in range(max_retries + 1):
            try:
                kwargs: dict[str, Any] = {
                    "model": self._model,
                    "messages": messages,
                    "temperature": 0.1,
                    "max_tokens": 2048,
                }
                if json_mode:
                    kwargs["response_format"] = {"type": "json_object"}

                response = self._client.chat.completions.create(**kwargs)
                raw = response.choices[0].message.content or ""

                if not json_mode:
                    return {"text": raw}

                # Strip markdown fences defensively
                cleaned = self._strip_fences(raw)
                return json.loads(cleaned)

            except json.JSONDecodeError as e:
                last_error = e
                if attempt < max_retries:
                    # Append a stricter reminder for the retry
                    messages.append({"role": "assistant", "content": raw})
                    messages.append({
                        "role": "user",
                        "content": (
                            "Your previous response was not valid JSON. "
                            "Return ONLY the JSON object, nothing else."
                        ),
                    })
                    time.sleep(0.5)
            except Exception as e:
                raise LLMError(f"LLM call failed: {e}") from e

        raise LLMError(
            f"Failed to parse JSON from LLM after {max_retries + 1} attempts. "
            f"Last error: {last_error}"
        )

    @staticmethod
    def _strip_fences(text: str) -> str:
        """Remove ```json ... ``` or ``` ... ``` wrappers."""
        text = text.strip()
        # Remove opening fence with optional language tag
        text = re.sub(r"^```[a-zA-Z]*\n?", "", text)
        # Remove closing fence
        text = re.sub(r"```$", "", text)
        return text.strip()
