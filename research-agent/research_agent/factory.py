from .agent import Agent
from .config import Settings
from .providers.fake import FakeLLM, FakeSearch


def make_agent(settings: Settings, demo: bool = False, save=lambda run: None) -> Agent:
    if demo:
        return Agent(FakeLLM(), FakeSearch(), settings, save)
    if not settings.anthropic_api_key:
        raise SystemExit("ANTHROPIC_API_KEY is not set. Add it to .env, or use demo mode.")
    from .providers.anthropic_provider import AnthropicProvider
    provider = AnthropicProvider(settings.anthropic_api_key, settings.research_model)
    return Agent(provider, provider, settings, save)
