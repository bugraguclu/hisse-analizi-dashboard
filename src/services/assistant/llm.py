"""Minimal streaming client for OpenAI-compatible chat completions (NVIDIA by default).

Uses httpx (already a dependency) instead of the openai SDK: only ``POST
/chat/completions`` with ``stream: true`` and function tools is needed.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx
import structlog

from src.core.config import settings

logger = structlog.get_logger(__name__)

#: A request that failed before anything streamed (connection, 5xx) is tried once more;
#: a 429 (provider quota) up to twice more, after the provider's Retry-After or a backoff.
_ATTEMPTS = 2
_BUSY_ATTEMPTS = 3
_RETRY_DELAY_SECONDS = 1.0
_BUSY_DELAYS_SECONDS = (3.0, 8.0)
_MAX_RETRY_AFTER_SECONDS = 12.0
_RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})


def _thinks_by_default(model: str) -> bool:
    """Nemotron and Qwen chat models think unless `enable_thinking` is false."""
    return any(family in model.lower() for family in ("nemotron", "qwen"))


class LLMError(Exception):
    """Provider failure, with a stable ``code`` for the client (never the provider's text)."""

    def __init__(self, code: str, status: int | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.status = status


class _Retryable(Exception):
    def __init__(self, error: LLMError, retry_after: float | None = None) -> None:
        super().__init__(error.code)
        self.error = error
        self.retry_after = retry_after


def _retry_after(value: str | None) -> float | None:
    """Seconds from a ``Retry-After`` header (delta form only), capped."""
    try:
        seconds = float(value) if value else None
    except ValueError:
        return None
    if seconds is None or seconds < 0:
        return None
    return min(seconds, _MAX_RETRY_AFTER_SECONDS)


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass
class TextDelta:
    text: str


@dataclass
class Completion:
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    finish_reason: str | None = None


StreamItem = TextDelta | Completion


class ChatModel(Protocol):
    model: str

    def stream_chat(
        self, messages: Sequence[dict[str, Any]], tools: Sequence[dict[str, Any]] | None
    ) -> AsyncGenerator[StreamItem, None]: ...


def _error_for_status(status: int) -> LLMError:
    if status in (401, 403):
        return LLMError("llm_auth", status)
    if status == 429:
        return LLMError("llm_busy", status)
    if status in (400, 404, 422):
        return LLMError("llm_bad_request", status)
    return LLMError("llm_unavailable", status)


@dataclass
class _Accumulator:
    content: list[str] = field(default_factory=list)
    calls: dict[int, dict[str, str]] = field(default_factory=dict)
    finish: str | None = None

    def add(self, chunk: dict[str, Any]) -> str | None:
        """Merge one streamed chunk; returns its text delta, if any."""
        text_out: list[str] = []
        for choice in chunk.get("choices") or []:
            delta = choice.get("delta") or {}
            text = delta.get("content")
            if isinstance(text, str) and text:
                self.content.append(text)
                text_out.append(text)
            for raw in delta.get("tool_calls") or []:
                index = raw["index"] if isinstance(raw.get("index"), int) else len(self.calls)
                slot = self.calls.setdefault(index, {"id": "", "name": "", "arguments": ""})
                if raw.get("id"):
                    slot["id"] = str(raw["id"])
                function = raw.get("function") or {}
                if function.get("name") and not slot["name"]:
                    slot["name"] = str(function["name"])
                if function.get("arguments"):
                    slot["arguments"] += str(function["arguments"])
            if choice.get("finish_reason"):
                self.finish = str(choice["finish_reason"])
        return "".join(text_out) or None

    def completion(self) -> Completion:
        tool_calls = [
            ToolCall(id=slot["id"] or f"call_{index}", name=slot["name"], arguments=slot["arguments"] or "{}")
            for index, slot in sorted(self.calls.items())
            if slot["name"]
        ]
        return Completion(content="".join(self.content), tool_calls=tool_calls, finish_reason=self.finish)


class OpenAICompatibleChat:
    """``POST {base_url}/chat/completions`` with SSE streaming and tool calls."""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        timeout_seconds: float,
        max_tokens: int,
        transport: httpx.AsyncBaseTransport | None = None,
        retry_delay: float = _RETRY_DELAY_SECONDS,
        busy_delays: Sequence[float] = _BUSY_DELAYS_SECONDS,
        fallback_model: str | None = None,
    ) -> None:
        self.model = model
        self._api_key = api_key
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._timeout = httpx.Timeout(connect=15.0, read=timeout_seconds, write=15.0, pool=15.0)
        self._max_tokens = max_tokens
        self._transport = transport
        self._retry_delay = retry_delay
        self._busy_delays = tuple(busy_delays)
        self._fallback_model = fallback_model or None

    def _body(self, messages: Sequence[dict[str, Any]], *, temperature: float, max_tokens: int) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": list(messages),
            "temperature": temperature,
            "top_p": 0.9,
            "max_tokens": max_tokens,
            "stream": True,
        }
        if _thinks_by_default(self.model):
            # These models reason before answering unless told not to: slower, and
            # short or tool-calling turns can come back empty. A system prompt
            # ("/no_think") or reasoning_effort does not switch it off; this does.
            body["chat_template_kwargs"] = {"enable_thinking": False}
        return body

    async def stream_chat(
        self, messages: Sequence[dict[str, Any]], tools: Sequence[dict[str, Any]] | None
    ) -> AsyncGenerator[StreamItem, None]:
        body = self._body(messages, temperature=0.2, max_tokens=self._max_tokens)
        if tools:
            body["tools"] = list(tools)
            body["tool_choice"] = "auto"
        async for item in self._run(body):
            yield item

    async def complete(
        self,
        messages: Sequence[dict[str, Any]],
        *,
        max_tokens: int = 400,
        temperature: float = 0.0,
        response_format: dict[str, Any] | None = None,
    ) -> str:
        """One non-tool completion (messages may carry images); returns its text. Same
        retries and fallback model as :meth:`stream_chat`."""
        body = self._body(messages, temperature=temperature, max_tokens=max_tokens)
        if response_format:
            body["response_format"] = response_format
        content = ""
        async for item in self._run(body):
            if isinstance(item, Completion):
                content = item.content
        return content

    async def complete_json(
        self,
        messages: Sequence[dict[str, Any]],
        schema: dict[str, Any],
        *,
        name: str = "answer",
        max_tokens: int = 400,
        temperature: float = 0.0,
    ) -> str:
        """One completion constrained to the JSON ``schema`` (OpenAI ``response_format``);
        returns the raw JSON text."""
        response_format = {"type": "json_schema", "json_schema": {"name": name, "schema": schema, "strict": True}}
        return await self.complete(messages, max_tokens=max_tokens, temperature=temperature, response_format=response_format)

    async def _run(self, body: dict[str, Any]) -> AsyncGenerator[StreamItem, None]:
        attempt = 0
        while True:
            attempt += 1
            acc = _Accumulator()
            try:
                async for text in self._stream_once(body, acc):
                    yield TextDelta(text)
            except _Retryable as e:
                busy = e.error.code == "llm_busy"
                if attempt >= (_BUSY_ATTEMPTS if busy else _ATTEMPTS):
                    if busy and self._fallback_model and body["model"] != self._fallback_model:
                        # The primary's quota is exhausted for now: one try on the fallback model.
                        logger.warning("llm_fallback", model=self._fallback_model, attempts=attempt)
                        body = {**body, "model": self._fallback_model}
                        if not _thinks_by_default(self._fallback_model):
                            body.pop("chat_template_kwargs", None)
                        attempt = _BUSY_ATTEMPTS - 1
                        continue
                    logger.warning("llm_gave_up", code=e.error.code, status=e.error.status, attempts=attempt)
                    raise e.error from e
                if busy:
                    backoff = self._busy_delays[min(attempt - 1, len(self._busy_delays) - 1)] if self._busy_delays else 0.0
                    delay = max(backoff, e.retry_after or 0.0)
                else:
                    delay = self._retry_delay
                logger.info("llm_retry", code=e.error.code, status=e.error.status, attempt=attempt, delay=delay)
                await asyncio.sleep(delay)
                continue
            yield acc.completion()
            return

    async def _stream_once(self, body: dict[str, Any], acc: _Accumulator) -> AsyncGenerator[str, None]:
        headers = {"Authorization": f"Bearer {self._api_key}", "Accept": "text/event-stream"}
        streamed = False
        try:
            async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
                async with client.stream("POST", self._url, json=body, headers=headers) as response:
                    if response.status_code != 200:
                        await response.aread()
                        error = _error_for_status(response.status_code)
                        if response.status_code in _RETRY_STATUSES:
                            raise _Retryable(error, _retry_after(response.headers.get("retry-after")))
                        raise error
                    async for line in _sse_lines(response):
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data)
                        except ValueError:
                            continue
                        if not isinstance(chunk, dict):
                            continue
                        if chunk.get("error"):
                            raise LLMError("llm_unavailable")
                        text = acc.add(chunk)
                        if text:
                            streamed = True
                            yield text
        except (LLMError, _Retryable):
            raise
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as e:
            raise _Retryable(LLMError("llm_unavailable" if isinstance(e, httpx.ConnectError) else "llm_timeout")) from e
        except httpx.TimeoutException as e:
            raise LLMError("llm_timeout") from e
        except httpx.HTTPError as e:
            error = LLMError("llm_unavailable")
            raise (error if streamed else _Retryable(error)) from e


async def _sse_lines(response: httpx.Response) -> AsyncGenerator[str, None]:
    """Lines of an event stream, split at newlines only.

    ``aiter_lines()`` also splits at U+2028, U+0085 and the like, which JSON strings may
    carry as is: the chunk would be cut in two and its text lost.
    """
    rest = b""
    async for data in response.aiter_bytes():
        *lines, rest = (rest + data).split(b"\n")
        for line in lines:
            yield line.decode("utf-8", "replace").rstrip("\r")
    if rest:
        yield rest.decode("utf-8", "replace")


def configured_model(
    model: str | None = None, *, fallback_model: str | None = None, timeout_seconds: float | None = None
) -> OpenAICompatibleChat | None:
    """The configured client (the assistant's model unless ``model`` is given), or ``None``
    when no API key is set (AI features disabled)."""
    key = settings.llm_effective_api_key
    if not key:
        return None
    return OpenAICompatibleChat(
        api_key=key,
        base_url=settings.llm_base_url,
        model=model or settings.llm_model,
        timeout_seconds=timeout_seconds or settings.llm_timeout_seconds,
        max_tokens=settings.llm_max_output_tokens,
        fallback_model=(settings.llm_fallback_model if model is None else fallback_model) or None,
    )
