"""Offline stand-ins: deterministic, free, and used by the tests and --demo.
Everything they return is invented and lives on reserved .example domains."""
import json
import re

from ..models import now
from .base import Page, ProviderError, SearchHit

PAGES = {
    "https://alpha.example/report": "Demo fact: the alpha study found that the method cut errors in half.",
    "https://beta.example/article": "Demo fact: the beta team reported only a small improvement from the method.",
}


class FakeSearch:
    def __init__(self, pages: dict[str, str] | None = None):
        self.pages = PAGES if pages is None else pages

    def search(self, query, domains, timeout):
        return [SearchHit(url, f"Demo page {i + 1}", snippet=text[:80]) for i, (url, text) in enumerate(self.pages.items())]

    def fetch(self, url, timeout):
        if url not in self.pages:
            raise ProviderError("tool error: url_not_accessible")
        return Page(self.pages[url], "Demo page", now())


class FakeLLM:
    """Answers each pipeline task from the prompt it receives."""

    def __init__(self):
        self.usage = {"input_tokens": 0, "output_tokens": 0, "web_searches": 0}
        self.prompts: list[tuple[str, str]] = []

    def complete(self, task, system, user, timeout):
        self.prompts.append((task, user))
        if task in ("plan", "followup"):
            out = {"subquestions": [{"question": "Does the method work?", "queries": [f"demo {task} query"]}]}
        elif task == "extract":
            page = user.split("<page>\n", 1)[1].split("\n</page>", 1)[0]
            out = {"excerpts": [page.split(". ")[0]]}
        elif task == "synthesize":
            found = re.findall(r"<evidence_(E\d+)>\n(.*?)\n</evidence_", user, re.S)
            out = {"claims": [{"text": text.replace("Demo fact: ", ""), "evidence_ids": [eid]} for eid, text in found],
                   "summary_claims": [0] if found else []}
        else:
            count = len(re.findall(r"<claim_\d+>", user))
            out = {"verdicts": [{"claim": i, "verdict": "supported"} for i in range(count)]}
        return json.dumps(out)
