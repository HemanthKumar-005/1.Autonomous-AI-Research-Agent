"""Parses responses shaped like the documented ones, through the real SDK types. No network."""
import pytest
from anthropic.types import Message

from research_agent.providers.anthropic_provider import AnthropicProvider
from research_agent.providers.base import ProviderError


class Client:
    def __init__(self, content):
        self.content, self.messages = content, self

    def create(self, **kwargs):
        return Message.model_validate({"id": "m", "type": "message", "role": "assistant", "model": "x",
                                       "content": self.content, "stop_reason": "end_turn",
                                       "usage": {"input_tokens": 10, "output_tokens": 5}})


def provider(*content):
    return AnthropicProvider("", "model", client=Client(list(content)))


USE = {"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search", "input": {"query": "q"}}


def test_search_results_and_snippets():
    p = provider(USE, {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1", "content": [
        {"type": "web_search_result", "url": "https://a.example", "title": "A", "encrypted_content": "x",
         "page_age": "April 30, 2025"}]},
        {"type": "text", "text": "quote", "citations": [{"type": "web_search_result_location",
         "url": "https://a.example", "title": "A", "cited_text": "Readable snippet.", "encrypted_index": "i"}]})
    hit, = p.search("q", [], 5)
    assert (hit.url, hit.snippet, hit.published) == ("https://a.example", "Readable snippet.", "April 30, 2025")
    assert p.usage["input_tokens"] == 10


def test_search_error_block_is_classified():
    p = provider(USE, {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1",
                       "content": {"type": "web_search_tool_result_error", "error_code": "too_many_requests"}})
    with pytest.raises(ProviderError) as e:
        p.search("q", [], 5)
    assert e.value.retryable


def test_fetch_success_and_error():
    ok = provider({"type": "web_fetch_tool_result", "tool_use_id": "srvtoolu_1", "content": {
        "type": "web_fetch_result", "url": "https://a.example", "content": {
            "type": "document", "title": "T", "source": {"type": "text", "media_type": "text/plain",
                                                           "data": "Page text"}}}})
    assert ok.fetch("https://a.example", 5).text == "Page text"
    bad = provider({"type": "web_fetch_tool_result", "tool_use_id": "srvtoolu_1", "content": {
        "type": "web_fetch_tool_result_error", "error_code": "url_not_accessible"}})
    with pytest.raises(ProviderError, match="url_not_accessible"):
        bad.fetch("https://a.example", 5)
