"""The model interface and the reply parser."""
import json
import time
from dataclasses import dataclass
from typing import Literal, Protocol


@dataclass
class Reply:
    text: str
    prompt_tokens: int
    completion_tokens: int
    latency_s: float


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


class VllmModel:
    """An OpenAI-compatible vLLM server serving the model under the name `llm`."""

    def __init__(self, base_url: str, temperature: float = 0.7, max_tokens: int = 400):
        import openai
        self.openai = openai
        self.client = openai.AsyncOpenAI(base_url=base_url, api_key="x", timeout=600, max_retries=0)
        self.temperature, self.max_tokens = temperature, max_tokens

    async def chat(self, messages: list[dict]) -> Reply:
        last = None
        for _ in range(3):
            t = time.time()
            try:
                r = await self.client.chat.completions.create(
                    model="llm", messages=messages, temperature=self.temperature,
                    max_tokens=self.max_tokens,
                    extra_body={"chat_template_kwargs": {"enable_thinking": False}})
            except self.openai.APIConnectionError as e:  # includes timeouts
                last = e
                continue
            except self.openai.APIStatusError as e:
                if e.status_code >= 500:
                    last = e
                    continue
                text = str(e).lower()
                if e.status_code == 400 and ("context length" in text or "maximum context" in text):
                    raise ContextOverflow(str(e)) from e
                raise ModelError(str(e)) from e
            return Reply(r.choices[0].message.content or "", r.usage.prompt_tokens,
                         r.usage.completion_tokens, time.time() - t)
        raise ModelError(f"three tries failed: {last}")


@dataclass
class Action:
    kind: Literal["cmd", "submit", "invalid"]
    value: str
    notes: str | None


def parse_reply(text: str) -> Action:
    """The first JSON object in the text holding a string `submit` or `cmd`."""
    decoder = json.JSONDecoder()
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
                return Action(kind, obj[kind], notes)
    return Action("invalid", text, None)
