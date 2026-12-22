"""Groq LLM client wrapper with exponential backoff retry and JSON recovery logic."""

import json
import logging
import os
import re
import time
from typing import Any, Dict, List, Optional
from dotenv import load_dotenv
from groq import (
    APIConnectionError,
    APIError,
    APITimeoutError,
    Groq,
    InternalServerError,
    NotFoundError,
    RateLimitError,
)

load_dotenv()

logger = logging.getLogger("autonomous_agent.llm")

MAX_RETRIES = 3
INITIAL_BACKOFF = 1.0

# Priority model list for fallback if requested model is unavailable / decommissioned
FALLBACK_MODELS = [
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "qwen/qwen3.8-27b",
]


class LLMGenerationError(Exception):
    """Raised when an LLM generation or parsing fails permanently."""


def clean_json_string(raw_text: str) -> str:
    """Strip markdown code fences and non-JSON preamble/postamble.

    Args:
        raw_text: Raw string returned by the LLM.

    Returns:
        Extracted and trimmed JSON string.
    """
    text = raw_text.strip()

    # Strip markdown code blocks (e.g. ```json ... ``` or ``` ...)
    if "```" in text:
        match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
        if match:
            text = match.group(1).strip()
        else:
            # Fallback line-by-line fence strip
            lines = [line for line in text.splitlines() if not line.strip().startswith("```")]
            text = "\n".join(lines).strip()

    # Extract JSON object substring between first '{' and last '}'
    first_brace = text.find("{")
    last_brace = text.rfind("}")
    if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
        text = text[first_brace : last_brace + 1]

    return text


class GroqClientWrapper:
    """Wrapper around Groq API with retries, backoff, and JSON repair."""

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        """Initialize the Groq client.

        Args:
            api_key: Optional Groq API key, defaults to GROQ_API_KEY env var.
            model: Optional model name, defaults to GROQ_MODEL env var.
        """
        self.api_key = api_key or os.getenv("GROQ_API_KEY")
        if not self.api_key:
            raise ValueError("GROQ_API_KEY environment variable is missing.")
        self.client = Groq(api_key=self.api_key)

        # GROQ_MODEL in .env overrides the first model in that list
        preferred_model = model or os.getenv("GROQ_MODEL")
        if preferred_model:
            self.models_to_try = [preferred_model] + [
                m for m in FALLBACK_MODELS if m != preferred_model
            ]
        else:
            self.models_to_try = list(FALLBACK_MODELS)

        self.active_model = self.models_to_try[0]
        self.retry_count = 0
        self.fallback_count = 0
        self.last_model_used = self.active_model

    def _call_with_retry(
        self,
        messages: List[Dict[str, str]],
        json_mode: bool = True,
    ) -> str:
        """Call Groq API with up to 3 retries and exponential backoff.

        Handles API errors, timeouts, rate limits, and model fallback.

        Args:
            messages: List of chat messages.
            json_mode: Whether to enforce json_object response format.

        Returns:
            The raw text content of the response.
        """
        models_to_try = [self.active_model] + [
            m for m in self.models_to_try if m != self.active_model
        ]

        last_exception: Optional[Exception] = None

        for model_idx, current_model in enumerate(models_to_try):
            if model_idx > 0:
                self.fallback_count += 1
                logger.warning(
                    "Fallback triggered: switching to model '%s' (fallback #%d).",
                    current_model,
                    self.fallback_count,
                )

            for attempt in range(1, MAX_RETRIES + 2):  # 1 initial + up to 3 retries
                try:
                    kwargs: Dict[str, Any] = {
                        "model": current_model,
                        "messages": messages,
                        "temperature": 0.2,
                    }
                    if json_mode:
                        kwargs["response_format"] = {"type": "json_object"}

                    response = self.client.chat.completions.create(**kwargs)
                    choice = response.choices[0]
                    content = choice.message.content or ""

                    # Record model used and update active model on success
                    self.last_model_used = current_model
                    if self.active_model != current_model:
                        logger.info(
                            "Model '%s' succeeded. Setting as active model.",
                            current_model,
                        )
                        self.active_model = current_model

                    return content

                except (NotFoundError, APIError) as e:
                    # Check for model not found or decommissioned
                    err_str = str(e).lower()
                    if "model_not_found" in err_str or "model_decommissioned" in err_str or "does not exist" in err_str:
                        logger.warning(
                            "Model '%s' is unavailable on this account/endpoint (%s). Falling back to next available model.",
                            current_model,
                            e,
                        )
                        last_exception = e
                        break  # Break inner retry loop to try next model in models_to_try

                    last_exception = e
                    if attempt <= MAX_RETRIES:
                        self.retry_count += 1
                        sleep_time = INITIAL_BACKOFF * (2 ** (attempt - 1))
                        logger.warning(
                            "Groq API error '%s' on attempt %d/%d for model '%s'. Retrying in %.1fs...",
                            e,
                            attempt,
                            MAX_RETRIES,
                            current_model,
                            sleep_time,
                        )
                        time.sleep(sleep_time)
                    else:
                        logger.error(
                            "Exhausted %d retries for model '%s' due to API error: %s",
                            MAX_RETRIES,
                            current_model,
                            e,
                        )

                except (APITimeoutError, APIConnectionError, RateLimitError, InternalServerError) as e:
                    last_exception = e
                    if attempt <= MAX_RETRIES:
                        self.retry_count += 1
                        sleep_time = INITIAL_BACKOFF * (2 ** (attempt - 1))
                        logger.warning(
                            "Transient Groq error '%s' on attempt %d/%d. Retrying in %.1fs...",
                            e,
                            attempt,
                            MAX_RETRIES,
                            sleep_time,
                        )
                        time.sleep(sleep_time)
                    else:
                        logger.error(
                            "Exhausted %d retries due to transient error: %s",
                            MAX_RETRIES,
                            e,
                        )


                except Exception as e:
                    last_exception = e
                    logger.error("Unexpected error during Groq API call: %s", e)
                    raise

        raise LLMGenerationError(
            f"Failed to generate completion after trying models and retries. Last error: {last_exception}"
        )

    def generate_json(
        self,
        messages: List[Dict[str, str]],
        system_prompt: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Generate a structured JSON response with retry and re-ask fallback.

        1. Calls the LLM with exponential backoff on API errors.
        2. Tries to parse the JSON output (stripping fences if present).
        3. If parsing fails, re-asks the LLM once with the error message.
        4. If it still fails, raises LLMGenerationError.

        Args:
            messages: List of chat messages (user/assistant context).
            system_prompt: Optional system instruction.

        Returns:
            Parsed dictionary from the LLM.
        """
        all_messages: List[Dict[str, str]] = []
        if system_prompt:
            all_messages.append({"role": "system", "content": system_prompt})
        all_messages.extend(messages)

        # First attempt
        raw_content = self._call_with_retry(all_messages, json_mode=True)
        cleaned = clean_json_string(raw_content)

        try:
            return json.loads(cleaned)
        except json.JSONDecodeError as initial_err:
            logger.warning(
                "Initial JSON parsing failed: %s. Raw preview: %s. Re-asking LLM once with error message...",
                initial_err,
                raw_content[:200],
            )

        # Re-ask the LLM once with the error message
        reask_messages = list(all_messages)
        reask_messages.append({"role": "assistant", "content": raw_content})
        reask_messages.append(
            {
                "role": "user",
                "content": (
                    f"Your response was not valid JSON. Parse error: {initial_err}. "
                    "Please return ONLY a valid JSON object matching the requested schema. "
                    "Do NOT include markdown formatting, backticks, or any conversational text."
                ),
            }
        )

        logger.info("Executing one-time JSON repair re-prompt to Groq...")
        reask_content = self._call_with_retry(reask_messages, json_mode=True)
        cleaned_reask = clean_json_string(reask_content)

        try:
            return json.loads(cleaned_reask)
        except json.JSONDecodeError as final_err:
            logger.error(
                "JSON repair attempt failed: %s. Content: %s",
                final_err,
                reask_content[:300],
            )
            raise LLMGenerationError(
                f"Failed to produce valid JSON even after re-prompting: {final_err}"
            )
