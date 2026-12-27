"""One small interface over the language models: OpenAI, Claude, or offline rules that need no account."""
from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, ValidationError

from energy_checker.config import MAX_OUTPUT_TOKENS, MODELS, PRICES


class ModelError(RuntimeError):
    """The provider gave no usable answer. The person sees this message; nothing else changes."""

    def __init__(self, message: str, usage: Usage | None = None):
        super().__init__(message)
        self.usage = usage


@dataclass(frozen=True)
class Usage:
    model: str
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def cost_usd(self) -> float:
        price_in, price_out = PRICES[self.model]
        return (self.input_tokens * price_in + self.output_tokens * price_out) / 1_000_000


class OpenAIModel:
    def __init__(self, model: str):
        import openai
        self.errors, self.model, self.client = openai.OpenAIError, model, openai.OpenAI(timeout=90)

    def generate(self, system: str, user: str, schema: type[BaseModel]) -> tuple[BaseModel, Usage]:
        try:
            response = self.client.responses.parse(model=self.model, instructions=system, input=user, text_format=schema,
                                                   max_output_tokens=MAX_OUTPUT_TOKENS, store=False)
        except (self.errors, ValidationError) as error:
            raise ModelError(f"OpenAI: {type(error).__name__}") from error
        usage = Usage(self.model, response.usage.input_tokens, response.usage.output_tokens)
        if response.status != "completed" or response.output_parsed is None:
            raise ModelError(f"OpenAI gave no usable answer ({response.status})", usage)
        return response.output_parsed, usage


class ClaudeModel:
    def __init__(self, model: str):
        import anthropic
        self.errors, self.model, self.client = anthropic.AnthropicError, model, anthropic.Anthropic(timeout=90)

    def generate(self, system: str, user: str, schema: type[BaseModel]) -> tuple[BaseModel, Usage]:
        try:
            response = self.client.beta.messages.parse(
                model=self.model, max_tokens=MAX_OUTPUT_TOKENS, system=system, output_format=schema,
                output_config={"effort": "medium"}, betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                messages=[{"role": "user", "content": user}])
        except (self.errors, ValidationError, ValueError) as error:
            raise ModelError(f"Claude: {type(error).__name__}") from error
        usage = Usage(self.model, response.usage.input_tokens, response.usage.output_tokens)
        if response.stop_reason != "end_turn" or response.parsed_output is None:
            raise ModelError(f"Claude gave no usable answer ({response.stop_reason})", usage)
        return response.parsed_output, usage


def get_model(provider: str):
    from energy_checker.offline import OfflineModel
    classes = {"openai": OpenAIModel, "claude": ClaudeModel, "offline": OfflineModel}
    if provider not in classes:
        raise ValueError(f"LLM_PROVIDER must be one of {', '.join(classes)}, not {provider!r}")
    if MODELS[provider] not in PRICES:
        raise ValueError(f"Add the price of {MODELS[provider]} to PRICES in config.py, so its cost can be limited")
    return classes[provider](MODELS[provider])
