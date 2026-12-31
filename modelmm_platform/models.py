"""Tool-calling model adapters, capability and cost routing, and usage limits."""
from dataclasses import dataclass
import json
import math
import os
from typing import Protocol

import modelmm as core

from .providers import ChatProvider, ProviderError


@dataclass(frozen=True)
class Call:
    name: str
    arguments: object  # A dict, or None when the model produced invalid JSON.


@dataclass(frozen=True)
class Reply:
    calls: tuple[Call, ...]
    input_tokens: int | None = None
    output_tokens: int | None = None


class Backend(Protocol):
    def complete(self, messages: list, tools: list, max_output: int, timeout: float) -> Reply: ...


@dataclass(frozen=True)
class Model:
    """Operator-declared facts used for routing. Prices are micro-USD per 1,000 tokens."""
    name: str
    version: str
    backend: Backend
    context_tokens: int
    quality: int = 1
    input_price: int = 0
    output_price: int = 0

    def cost(self, input_tokens, output_tokens):
        return math.ceil((input_tokens * self.input_price + output_tokens * self.output_price) / 1000)

    def identity(self):
        return [self.name, self.version, self.context_tokens, self.quality, self.input_price, self.output_price]


def estimate_tokens(*values):
    """Rough size for reservations. Reported usage replaces it when available."""
    return math.ceil(sum(len(core.encode(value).encode()) for value in values) / 3)


def route(models, input_tokens, max_output, *, tokens, cost, excluded=(), prefer="cost"):
    """Return the best eligible model, or the reason that none is eligible."""
    available = [model for model in models if model.name not in excluded]
    if not available:
        return None, "models_unavailable"
    fits = [model for model in available if input_tokens + max_output <= model.context_tokens]
    if not fits:
        return None, "context_limit"
    affordable = [model for model in fits if input_tokens + max_output <= tokens
                  and model.cost(input_tokens, max_output) <= cost]
    if not affordable:
        return None, "budget_exhausted"

    def rank(model):
        price = input_tokens * model.input_price + max_output * model.output_price
        return (price, -model.quality) if prefer == "cost" else (-model.quality, price)

    return min(affordable, key=rank), None


class ChatBackend:
    """OpenAI-compatible chat completions with function tools."""

    def __init__(self, url, model, key=None, output_field="max_completion_tokens"):
        core.require(output_field in {"max_tokens", "max_completion_tokens"}, "Unknown output limit field")
        self.provider = ChatProvider(url, model, key)
        self.output_field = output_field

    def complete(self, messages, tools, max_output, timeout):
        body = self.provider.post({"messages": messages, "tools": tools, self.output_field: max_output}, timeout)
        try:
            calls = []
            for item in body["choices"][0]["message"].get("tool_calls") or []:
                try:
                    arguments = json.loads(item["function"]["arguments"])
                except (ValueError, TypeError):
                    arguments = None
                calls.append(Call(str(item["function"]["name"]), arguments if isinstance(arguments, dict) else None))
            usage = body.get("usage") or {}
            counts = [usage.get(key) for key in ("prompt_tokens", "completion_tokens")]
        except (AttributeError, IndexError, KeyError, TypeError) as exc:
            raise ProviderError("The model returned an unusable response") from exc
        return Reply(tuple(calls), *(count if type(count) is int and count >= 0 else None for count in counts))


def load_models(path):
    """Read a trusted model file. Secrets stay in the environment and are named by key_env."""
    entries = core.load(path)
    core.require(isinstance(entries, list) and 0 < len(entries) <= 8, "List one to eight models")
    models = []
    required = {"name", "url", "model", "context_tokens"}
    for entry in entries:
        core.require(isinstance(entry, dict) and required <= entry.keys() <= required | {
            "key_env", "quality", "input_price", "output_price", "output_field"}, "Unknown or missing model fields")
        core.require(all(isinstance(entry[key], str) and entry[key] for key in ("name", "url", "model")),
                     "Model name, url and model must be text")
        numbers = {key: entry.get(key, default) for key, default in (
            ("context_tokens", None), ("quality", 1), ("input_price", 0), ("output_price", 0))}
        core.require(all(type(value) is int and value >= 0 for value in numbers.values())
                     and numbers["context_tokens"] > 0, "Model limits and prices must be nonnegative integers")
        key = None
        if entry.get("key_env"):
            key = os.environ.get(entry["key_env"])
            core.require(bool(key), f"Set the environment variable {entry['key_env']}")
        field = entry.get("output_field", "max_completion_tokens")
        models.append(Model(entry["name"], core.fingerprint([entry["url"], entry["model"], field])[:16],
                            ChatBackend(entry["url"], entry["model"], key, field), **numbers))
    core.require(len({model.name for model in models}) == len(models), "Model names must be unique")
    return tuple(models)


def models_from_env():
    """Return configured models, or None to use the offline stand-ins."""
    path = os.environ.get("MODELMM_MODELS")
    return load_models(path) if path else None
