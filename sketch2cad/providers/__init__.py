from .base import Completion, Document, Image, Message, ModelProvider, ProviderError, Usage

# Models offered in the UI / CLI. Add new providers here.
AVAILABLE_MODELS = {
    "Claude Opus 5.5": ("anthropic", "claude-opus-5-5"),
    "Claude Sonnet 5.5": ("anthropic", "claude-sonnet-5-5"),
    "Claude Haiku 5.5": ("anthropic", "claude-haiku-5-5"),
}


def get_provider(label: str, **kwargs) -> ModelProvider:
    vendor, model_id = AVAILABLE_MODELS[label]
    if vendor == "anthropic":
        from .anthropic_provider import AnthropicProvider

        return AnthropicProvider(model=model_id, **kwargs)
    raise ValueError(f"Unknown provider vendor: {vendor}")


__all__ = [
    "AVAILABLE_MODELS",
    "Completion",
    "Document",
    "Image",
    "Message",
    "ModelProvider",
    "ProviderError",
    "Usage",
    "get_provider",
]
