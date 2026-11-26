"""Model-agnostic interface.

The pipeline only talks to `ModelProvider`. Supporting another model
(OpenAI, Gemini, a local or fine-tuned model) means adding one subclass
and registering it in `providers/__init__.py`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class Image:
    data: bytes
    media_type: str  # e.g. "image/png", "image/jpeg"


@dataclass
class Document:
    data: bytes
    media_type: str  # "application/pdf"
    name: str = ""


@dataclass
class Message:
    role: str  # "user" or "assistant"
    text: str
    images: list[Image] = field(default_factory=list)
    documents: list[Document] = field(default_factory=list)


@dataclass
class Usage:
    """Token usage of one model call. `model` is the model that actually answered."""

    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    purpose: str = ""  # "generate", "fix", "review", "refine" - filled in by the pipeline

    @property
    def total_input(self) -> int:
        return self.input_tokens + self.cache_write_tokens + self.cache_read_tokens


@dataclass
class Completion:
    text: str
    usage: Usage


class ModelProvider(ABC):
    """Anything that can turn a system prompt + chat history into text."""

    name: str = "base"

    @abstractmethod
    def complete(self, system: str, messages: list[Message]) -> Completion:
        """Return the model's reply and the tokens it used."""


class ProviderError(RuntimeError):
    """Raised when the model call fails or the model declines the request."""
