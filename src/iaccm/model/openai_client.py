"""OpenAI-compatible backend — any endpoint that speaks the OpenAI chat API: a hosted open-weight
provider (e.g. Featherless), a local server (Ollama / vLLM), or OpenAI itself. Select it with
``--provider featherless`` (or `ollama`/`openai`/…), or ``IACCM_MODEL_PROVIDER=featherless``.

Vision is sent as ``image_url`` content blocks; structured output is the shared prompted-JSON
``parse`` inherited from ``ModelClient`` (so this backend needs no override). The chosen model MUST
be vision-capable for ingest and identification — pick an open VLM (e.g. a Qwen-VL / Llama-Vision).
PDF attachment is not supported here (the agent renders pages to images, which is what ingest uses).
"""

from __future__ import annotations

import base64
import os
import re
from pathlib import Path
from typing import Any

from ..config import Settings, get_settings
from .base import ModelClient, PdfRef, guess_media_type


def _data_url(path: Path) -> str:
    b64 = base64.b64encode(Path(path).read_bytes()).decode()
    return f"data:{guess_media_type(path)};base64,{b64}"


_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


def _strip_thinking(text: str) -> str:
    """Drop any ``<think>…</think>`` reasoning trace a model emits inline, so the shared
    prompted-JSON parse sees only the answer (a trace can contain stray braces)."""
    return _THINK.sub("", text).strip()


_CTX_LIMIT = re.compile(r"context length.*?\bis (\d+) tokens", re.IGNORECASE)
_CTX_PROMPT = re.compile(r"prompt has (\d+) tokens", re.IGNORECASE)
_MIN_OUTPUT = 1024  # below this an answer (let alone a thinking trace) won't fit; let the 400 stand


def _fit_max_tokens(message: str) -> int | None:
    """From a ``context_length_exceeded`` 400, the largest ``max_tokens`` that fits the window
    (with a small margin), or ``None`` if the message can't be parsed or leaves too little room."""
    limit, prompt = _CTX_LIMIT.search(message), _CTX_PROMPT.search(message)
    if not (limit and prompt):
        return None
    room = int(limit.group(1)) - int(prompt.group(1)) - 64
    return room if room >= _MIN_OUTPUT else None


# Providers known (or expected) to forward ``chat_template_kwargs`` to the model's chat template.
# OpenAI itself rejects unknown body fields, so this is an allowlist, not "any non-Anthropic".
_TEMPLATE_KWARGS_PROVIDERS = frozenset({"vllm", "featherless"})


def _resolve_key(provider: str, configured: str) -> str:
    """API key for an OpenAI-compatible provider: the PROVIDER-specific env var wins (e.g.
    ``FEATHERLESS_API_KEY``) so several providers' keys can sit in ``.env`` without colliding; then
    the generic ``IACCM_MODEL_API_KEY``, then ``OPENAI_API_KEY``. A placeholder is the last resort
    for keyless local endpoints (Ollama ignores the key)."""
    return (
        os.environ.get(f"{provider.upper()}_API_KEY", "")
        or configured
        or os.environ.get("OPENAI_API_KEY", "")
        or "-"
    )


class OpenAICompatibleClient(ModelClient):
    def __init__(self, settings: Settings | None = None) -> None:
        from openai import OpenAI  # lazy

        self.settings = settings or get_settings()
        m = self.settings.model
        self._client = OpenAI(base_url=m.endpoint, api_key=_resolve_key(m.provider, m.api_key))
        self.model_name = m.name

    def generate(
        self,
        prompt: str,
        *,
        system: str | None = None,
        images: list[Path] | None = None,
        pdf: PdfRef | None = None,
        max_tokens: int = 16000,
    ) -> str:
        if pdf is not None:
            raise NotImplementedError(
                "PDF attachment is not supported on the OpenAI-compatible backend; "
                "ingest renders pages to images."
            )
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        for img in images or []:
            content.append({"type": "image_url", "image_url": {"url": _data_url(img)}})
        messages: list[dict[str, Any]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": content})
        extra: dict[str, Any] = {}
        m = self.settings.model
        if m.provider.lower() in _TEMPLATE_KWARGS_PROVIDERS and not m.thinking:
            # vLLM-style servers pass this to the chat template; Qwen3.5/3.6 then answer without
            # a trace (faster, and the trace no longer eats a capped context window).
            extra["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}
        from openai import BadRequestError  # lazy

        try:
            resp = self._client.chat.completions.create(
                model=self.model_name,
                messages=messages,  # type: ignore[arg-type]
                max_tokens=max_tokens,
                **extra,
            )
        except BadRequestError as e:
            # Hosted plans (e.g. Featherless) cap prompt + max_tokens at a context window smaller
            # than the model's. The 400 names the limit and the prompt size: retry once with
            # max_tokens shrunk to fit rather than failing the turn.
            fit = _fit_max_tokens(str(e))
            if fit is None or fit >= max_tokens:
                raise
            resp = self._client.chat.completions.create(
                model=self.model_name,
                messages=messages,  # type: ignore[arg-type]
                max_tokens=fit,
                **extra,
            )
        return _strip_thinking(resp.choices[0].message.content or "")

    # parse() is inherited from ModelClient (shared prompted-JSON structured output over generate).
