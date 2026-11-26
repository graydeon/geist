"""The model interface and the reply parser."""
import asyncio
import json
import re
import time
from dataclasses import dataclass
from typing import Literal, Protocol


@dataclass
class Reply:
    text: str
    prompt_tokens: int
    completion_tokens: int
    latency_s: float
    cost: float | None = None        # reported by the hosted API; vLLM reports none
    reasoning: str | None = None     # logged, never shown to any agent
    provider: str | None = None
    model: str | None = None         # the model the server says answered
    reasoning_tokens: int | None = None


class ContextOverflow(Exception):
    pass


class ModelError(Exception):
    pass


class Model(Protocol):
    async def chat(self, messages: list[dict]) -> Reply: ...


class ScriptedModel:
    """Returns the given replies in order (raising any that are exceptions), then submits forever."""

    def __init__(self, replies: list):
        self.replies = list(replies)
        self.calls: list[list[dict]] = []

    async def chat(self, messages: list[dict]) -> Reply:
        self.calls.append([dict(m) for m in messages])
        item = self.replies.pop(0) if self.replies else '{"submit": "done"}'
        if isinstance(item, Exception):
            raise item
        return Reply(item, 0, 0, 0.0)


OVERFLOW = re.compile(r"context (length|window)|maximum context|too long|too many tokens|exceeds? .*context",
                      re.IGNORECASE)


class VllmModel:
    """An OpenAI-compatible chat server: our own vLLM (model `llm`) or a hosted API."""

    def __init__(self, base_url: str, model: str = "llm", api_key: str = "x", temperature: float = 0.7,
                 max_tokens: int = 400, extra_body: dict | None = None, retry_wait: float = 5.0):
        import openai
        self.openai = openai
        self.client = openai.AsyncOpenAI(base_url=base_url, api_key=api_key, timeout=600, max_retries=0)
        self.model, self.temperature, self.max_tokens = model, temperature, max_tokens
        self.extra_body = {"chat_template_kwargs": {"enable_thinking": False}} if extra_body is None else extra_body
        self.retry_wait = retry_wait

    async def chat(self, messages: list[dict]) -> Reply:
        last = None
        for attempt in range(3):
            if attempt:
                await asyncio.sleep(self.retry_wait * attempt)
            t = time.time()
            try:
                r = await self.client.chat.completions.create(
                    model=self.model, messages=messages, temperature=self.temperature,
                    max_tokens=self.max_tokens, extra_body=self.extra_body)
            except self.openai.APIConnectionError as e:  # includes timeouts
                last = e
                continue
            except self.openai.APIStatusError as e:
                if e.status_code >= 500 or e.status_code == 429:
                    last = e
                    continue
                if e.status_code in (400, 413) and OVERFLOW.search(str(e)):
                    raise ContextOverflow(str(e)) from e
                raise ModelError(str(e)) from e
            return reply_from(r, time.time() - t)
        raise ModelError(f"three tries failed: {last}")


def reply_from(r, latency_s: float) -> Reply:
    """A Reply from a chat completion, keeping the fields hosted APIs add."""
    message = r.choices[0].message
    reasoning = getattr(message, "reasoning", None) or getattr(message, "reasoning_content", None)
    return Reply(message.content or "", r.usage.prompt_tokens, r.usage.completion_tokens, latency_s,
                 cost=getattr(r.usage, "cost", None), reasoning=reasoning or None,
                 provider=getattr(r, "provider", None), model=getattr(r, "model", None),
                 reasoning_tokens=getattr(getattr(r.usage, "completion_tokens_details", None), "reasoning_tokens", None))


@dataclass
class Action:
    kind: Literal["cmd", "submit", "invalid"]
    value: str
    notes: str | None
    read: Literal["strict", "lenient", "invalid"] = "strict"


def parse_reply(text: str) -> Action:
    """The first JSON object in the text holding a string `cmd` or a `submit`.

    Strict JSON with string values first. Failing that, lenient: raw control characters inside
    strings are allowed, and a `submit` that is an object, list or number becomes its JSON text."""
    for read, decoder in (("strict", json.JSONDecoder()), ("lenient", json.JSONDecoder(strict=False))):
        for i, ch in enumerate(text):
            if ch != "{":
                continue
            try:
                obj, _ = decoder.raw_decode(text, i)
            except ValueError:
                continue
            if not isinstance(obj, dict):
                continue
            notes = obj.get("notes") if isinstance(obj.get("notes"), str) else None
            for kind in ("submit", "cmd"):
                if isinstance(obj.get(kind), str):
                    return Action(kind, obj[kind], notes, read)
            report = obj.get("submit")
            if read == "lenient" and isinstance(report, (dict, list, int, float)) and not isinstance(report, bool):
                return Action("submit", json.dumps(report, ensure_ascii=False, indent=1), notes, read)
    return Action("invalid", text, None, "invalid")
