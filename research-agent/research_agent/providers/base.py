"""The two interfaces the agent depends on. Swap vendors by implementing these."""
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


class ProviderError(Exception):
    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


@dataclass
class SearchHit:
    url: str
    title: str
    snippet: str = ""
    published: str | None = None


@dataclass
class Page:
    text: str
    title: str
    retrieved_at: datetime


class LLMProvider(Protocol):
    usage: dict[str, int]

    def complete(self, task: str, system: str, user: str, timeout: float) -> str: ...


class SearchProvider(Protocol):
    def search(self, query: str, domains: list[str], timeout: float) -> list[SearchHit]: ...

    def fetch(self, url: str, timeout: float) -> Page: ...
