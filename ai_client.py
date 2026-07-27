"""Provider-agnostic LLM client for the generator scripts.

Configuration (environment variables):
    AI_PROVIDER  anthropic (default) | openai | gemini
    AI_API_KEY   API key for the chosen provider. Falls back to the provider's
                 own variable: ANTHROPIC_API_KEY, OPENAI_API_KEY, or GEMINI_API_KEY.
    AI_MODEL     optional model override (see DEFAULT_MODELS below)
"""

from __future__ import annotations

import os

import requests

DEFAULT_MODELS = {
    "anthropic": "claude-opus-5",
    "openai": "gpt-4o",
    "gemini": "gemini-2.5-flash",
}

PROVIDER_KEY_VARS = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "gemini": "GEMINI_API_KEY",
}

MAX_TOKENS = 16000  # response cap for the anthropic provider
TIMEOUT = 600  # seconds, for the plain-HTTP providers


class AIError(Exception):
    """Any provider or configuration problem, with a user-facing message."""


def _config() -> tuple[str, str, str | None]:
    provider = os.environ.get("AI_PROVIDER", "anthropic").lower()
    if provider not in DEFAULT_MODELS:
        raise AIError(
            f"unknown AI_PROVIDER {provider!r} - use one of: {', '.join(sorted(DEFAULT_MODELS))}"
        )
    model = os.environ.get("AI_MODEL") or DEFAULT_MODELS[provider]
    key = os.environ.get("AI_API_KEY") or os.environ.get(PROVIDER_KEY_VARS[provider])
    return provider, model, key


def _missing_key_message(provider: str) -> str:
    return (
        f"no API key found for provider {provider!r} - set AI_API_KEY "
        f"(or {PROVIDER_KEY_VARS[provider]})"
    )


def model_label() -> str:
    provider, model, _ = _config()
    return f"{provider}/{model}"


def generate(prompt: str) -> str:
    """Send one prompt to the configured provider and return the response text."""
    provider, model, key = _config()
    if provider == "anthropic":
        # No explicit key is still allowed here: the SDK can also resolve
        # credentials from an `ant auth login` profile.
        return _generate_anthropic(prompt, model, key)
    if not key:
        raise AIError(_missing_key_message(provider))
    if provider == "openai":
        return _generate_openai(prompt, model, key)
    return _generate_gemini(prompt, model, key)


def _generate_anthropic(prompt: str, model: str, key: str | None) -> str:
    import anthropic

    client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
    try:
        with client.messages.stream(
            model=model,
            max_tokens=MAX_TOKENS,
            messages=[{"role": "user", "content": prompt}],
        ) as stream:
            response = stream.get_final_message()
    except anthropic.AuthenticationError:
        raise AIError(f"invalid Anthropic credentials - {_missing_key_message('anthropic')}")
    except TypeError:
        # The SDK raises TypeError when it finds no credentials at all
        raise AIError(_missing_key_message("anthropic"))
    except anthropic.APIConnectionError:
        raise AIError("could not reach the Anthropic API - check your network connection")
    except anthropic.APIStatusError as exc:
        raise AIError(f"Anthropic API error ({exc.status_code}): {exc.message}")
    if response.stop_reason == "refusal":
        raise AIError("the model declined this request (safety refusal)")
    return "".join(block.text for block in response.content if block.type == "text").strip()


def _post_json(url: str, headers: dict, payload: dict, provider: str) -> dict:
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=TIMEOUT)
    except requests.exceptions.RequestException as exc:
        raise AIError(f"could not reach the {provider} API: {exc}")
    if response.status_code != 200:
        raise AIError(f"{provider} API error ({response.status_code}): {response.text[:300]}")
    return response.json()


def _generate_openai(prompt: str, model: str, key: str) -> str:
    data = _post_json(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        payload={"model": model, "messages": [{"role": "user", "content": prompt}]},
        provider="openai",
    )
    try:
        return data["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError):
        raise AIError(f"unexpected response from openai: {str(data)[:300]}")


def _generate_gemini(prompt: str, model: str, key: str) -> str:
    data = _post_json(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": key},
        payload={"contents": [{"parts": [{"text": prompt}]}]},
        provider="gemini",
    )
    try:
        parts = data["candidates"][0]["content"]["parts"]
        return "".join(part.get("text", "") for part in parts).strip()
    except (KeyError, IndexError, TypeError):
        raise AIError(f"unexpected response from gemini: {str(data)[:300]}")
