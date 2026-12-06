"""The model interface and the reply parser."""
import asyncio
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
    finish_reason: str | None = None
    raw_message: dict | None = None  # what the server sent, kept only when content is empty or has tool calls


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
        item = self.replies.pop(0) if self.replies else "DONE\ndone"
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
    choice = r.choices[0]
    message = choice.message
    # a record only: tool calls are never run
    raw = message.model_dump(mode="json") if not message.content or getattr(message, "tool_calls", None) else None
    reasoning = getattr(message, "reasoning", None) or getattr(message, "reasoning_content", None)
    return Reply(message.content or "", r.usage.prompt_tokens, r.usage.completion_tokens, latency_s,
                 cost=getattr(r.usage, "cost", None), reasoning=reasoning or None,
                 provider=getattr(r, "provider", None), model=getattr(r, "model", None),
                 reasoning_tokens=getattr(getattr(r.usage, "completion_tokens_details", None), "reasoning_tokens", None),
                 finish_reason=getattr(choice, "finish_reason", None), raw_message=raw)


@dataclass
class Action:
    kind: Literal["cmd", "submit", "check", "invalid"]
    value: str
    notes: str | None
    read: Literal["block", "done", "check", "invalid"]


OPENING = re.compile(r"(.*?)```[\w.+-]*\s*")


def parse_reply(text: str) -> Action:
    """A command in the first fenced block, a submit on a DONE line, or a CHECK line, whichever comes first.

    The block's text is the command exactly as written. A DONE line is one that reads DONE once
    whitespace and * # : . are stripped; every other line is the report (agents put it before or after). A block opens on any line
    that ends with three backticks and an optional language word; text before them is notes.
    Known limit: a command holding a line that starts with three backticks (a heredoc writing
    markdown) is cut at that line, since that line closes the block."""
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if line.strip(" \t*#:.") == "DONE":
            return Action("submit", "\n".join(lines[:i] + lines[i + 1:]).strip(), None, "done")
        if line.strip(" \t*#:.") == "CHECK":
            return Action("check", "", None, "check")
        if opening := OPENING.fullmatch(line):
            close = next((j for j in range(i + 1, len(lines)) if lines[j].startswith("```")), None)
            if close is None or not "".join(lines[i + 1:close]).strip():
                break
            notes = "\n".join(lines[:i] + [opening[1]] * bool(opening[1].strip()) + lines[close + 1:]).strip()
            command = "\n".join(lines[i + 1:close])
            if command.strip() == "CHECK":   # agents wrap CHECK in a block like every other reply
                return Action("check", "", notes or None, "check")
            return Action("cmd", command, notes or None, "block")
    return Action("invalid", text, None, "invalid")
