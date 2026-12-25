"""The state machine: plan -> gather -> extract -> (follow up) -> synthesize -> check -> report."""
import hashlib
import html
import json
import time
import uuid
from datetime import date, datetime

from pydantic import BaseModel, ValidationError

from . import prompts
from .budget import Budget, BudgetExceeded
from .config import Settings
from .models import (Claim, Draft, Event, Evidence, Excerpts, Plan, ResearchRequest, Run, Source, Verdicts, now)
from .providers.base import LLMProvider, ProviderError, SearchHit, SearchProvider
from .report import build_report
from .safety import as_data, canonical_url, in_domains, is_web_url, redact, strip_links

DEPTH = {"quick": {"results": 2, "followups": 0}, "standard": {"results": 3, "followups": 2}}
MIN_SOURCES = 2          # evidence from fewer sources than this counts as "thin"
RESERVED_LLM_CALLS = 3   # keep enough budget to write and check the report
RESERVED_TIME = 0.3      # same idea for the clock: stop gathering with 30% left


def squash(text: str) -> str:
    return " ".join(text.split()).casefold()


def too_old_or_new(published: str | None, request: ResearchRequest) -> bool:
    """Filter only when the date is readable. Unknown dates are kept and reported."""
    for fmt in ("%B %d, %Y", "%Y-%m-%d"):
        try:
            day: date = datetime.strptime(published or "", fmt).date()
        except ValueError:
            continue
        c = request.constraints
        return bool((c.date_from and day < c.date_from) or (c.date_to and day > c.date_to))
    return False


class Agent:
    def __init__(self, llm: LLMProvider, search: SearchProvider, settings: Settings, save=lambda run: None,
                 sleep=time.sleep):
        self.llm, self.search, self.settings, self.save, self.sleep = llm, search, settings, save, sleep

    # ---- plumbing ----
    def new_run(self, request: ResearchRequest) -> Run:
        return Run(id=uuid.uuid4().hex, request=request)

    def budget(self) -> Budget:
        s = self.settings
        return Budget(s.max_searches, s.max_fetches, s.max_llm_calls, s.max_seconds)

    def log(self, run: Run, step: str, detail: str) -> None:
        run.events.append(Event(step=step, detail=redact(detail)[:300]))
        self.save(run)

    def call(self, run: Run, budget: Budget, kind: str, label: str, fn):
        """Single gateway for external calls: budget, timeout, bounded retry, audit."""
        for attempt in range(self.settings.max_retries + 1):
            budget.spend(kind)
            started = time.monotonic()
            try:
                result = fn(min(budget.remaining_time(), 90))
                self.log(run, kind, f"ok {label} ({time.monotonic() - started:.1f}s)")
                return result
            except ProviderError as e:
                self.log(run, kind, f"failed {label}: {e}")
                if not e.retryable or attempt == self.settings.max_retries:
                    raise
                self.sleep(min(2 ** attempt, max(budget.remaining_time(), 0)))

    def ask(self, run: Run, budget: Budget, task: str, system: str, user: str, shape: type[BaseModel]):
        """Get JSON from the model and validate it, with one repair attempt."""
        schema = json.dumps(shape.model_json_schema())
        system = f"{system}\nReply with only a JSON object matching this schema:\n{schema}"
        for attempt in range(2):
            text = self.call(run, budget, "llm", task, lambda t: self.llm.complete(task, system, user, t))
            try:
                return shape.model_validate_json(text[text.find("{"): text.rfind("}") + 1])
            except ValidationError as e:
                self.log(run, "validate", f"{task}: invalid JSON from model (attempt {attempt + 1})")
                user = f"{user}\n\nYour last reply was invalid: {str(e)[:300]}. Return valid JSON only."
        raise ProviderError(f"{task}: model never returned valid JSON")

    # ---- stages ----
    def plan(self, run: Run, budget: Budget | None = None) -> Run:
        budget = budget or self.budget()
        try:
            c = run.request.constraints
            user = (f"Today: {now().date()}\nDate range: {c.date_from or 'any'} to {c.date_to or 'any'}\n"
                    f"Depth: {c.depth}\n{as_data('question', run.request.question)}")
            run.plan = self.ask(run, budget, "plan", prompts.PLAN, user, Plan)
            run.status = "planned"
            self.log(run, "plan", f"{len(run.plan.subquestions)} sub-questions")
        except (ProviderError, BudgetExceeded) as e:
            self.fail(run, str(e))
        return run

    def execute(self, run: Run, budget: Budget | None = None) -> Run:
        budget = budget or self.budget()
        run.status = "running"
        notes: list[str] = []  # problems the reader should know about
        try:
            depth = DEPTH[run.request.constraints.depth]
            # Round-robin, so one sub-question cannot use up the whole budget.
            todo = [(i, sub.queries[n]) for n in range(3)
                    for i, sub in enumerate(run.plan.subquestions) if n < len(sub.queries)]
            try:
                self.gather(run, budget, todo, depth["results"], notes)
                for _ in range(depth["followups"]):
                    thin = self.thin(run)
                    if not thin:
                        break
                    try:
                        user = "\n".join(as_data(f"subquestion_{i}", run.plan.subquestions[i].question) for i in thin)
                        extra = self.ask(run, budget, "followup", prompts.FOLLOWUP, user, Plan)
                        self.gather(run, budget, [(i, s.queries[0]) for i, s in zip(thin, extra.subquestions)],
                                    depth["results"], notes)
                    except ProviderError as e:
                        notes.append(f"A follow-up search round failed: {redact(str(e))[:150]}")
                        break
            except BudgetExceeded as e:
                notes.append(f"Research stopped early: {e}.")
                self.log(run, "limit", str(e))

            claims, draft = [], Draft()
            if run.evidence:
                draft = self.synthesize(run, budget)
                claims = self.check(run, budget, draft)
            for i in self.thin(run):
                notes.append(f"Limited evidence (fewer than {MIN_SOURCES} sources): "
                             f"{run.plan.subquestions[i].question}")
            run.report = build_report(run, draft, claims, notes)
            run.status = "completed"
            self.log(run, "report", f"{len(run.report.findings)} findings, {len(run.report.unverified)} unverified")
        except (ProviderError, BudgetExceeded) as e:
            self.fail(run, str(e))
        finally:
            run.usage = {**getattr(self.llm, "usage", {}), "seconds": round(budget.elapsed(), 2),
                         **{f"{k}_calls": v for k, v in budget.used.items()}}
            self.save(run)
        return run

    def research(self, request: ResearchRequest) -> Run:
        budget = self.budget()
        run = self.plan(self.new_run(request), budget)
        return self.execute(run, budget) if run.status == "planned" else run

    def fail(self, run: Run, message: str) -> None:
        run.status, run.error = "failed", redact(message)[:500]
        self.log(run, "error", run.error)

    def keep_time_for_report(self, budget: Budget) -> None:
        if budget.remaining_time() < budget.seconds * RESERVED_TIME:
            raise BudgetExceeded("remaining time is reserved for the report")

    def thin(self, run: Run) -> list[int]:
        cited = {e.source_id for e in run.evidence}
        return [i for i in range(len(run.plan.subquestions))
                if sum(1 for s in run.sources if s.id in cited and i in s.subquestions) < MIN_SOURCES]

    def gather(self, run, budget, todo, per_query, notes) -> None:
        errors = 0
        for index, query in todo:
            self.keep_time_for_report(budget)
            try:
                domains = run.request.constraints.domains
                hits = self.call(run, budget, "search", f"'{query}'",
                                 lambda t: self.search.search(query, domains, t))
            except ProviderError as e:
                errors += 1
                notes.append(f"A search failed: {redact(str(e))[:150]}")
                continue
            if not hits:
                self.log(run, "search", f"no results for '{query}'")
            taken = 0
            for hit in hits:
                if taken >= per_query:
                    break
                taken += self.add_source(run, budget, index, hit)
        if todo and errors == len(todo) and not run.sources:
            raise ProviderError("every search failed; see the trace")

    def add_source(self, run: Run, budget: Budget, index: int, hit: SearchHit) -> int:
        request = run.request
        if (not is_web_url(hit.url) or not in_domains(hit.url, request.constraints.domains)
                or too_old_or_new(hit.published, request)):
            return 0
        key = canonical_url(hit.url)
        for source in run.sources:
            if canonical_url(source.url) == key:
                if index not in source.subquestions:
                    source.subquestions.append(index)
                return 0
        self.keep_time_for_report(budget)
        error, level, retrieved = None, "full_page", None
        try:
            page = self.call(run, budget, "fetch", hit.url, lambda t: self.search.fetch(hit.url, t))
            text, title, retrieved = page.text, hit.title or page.title, page.retrieved_at
        except ProviderError as e:
            error = redact(str(e))[:150]
            if not hit.snippet:
                return 0
            text, title, level = hit.snippet, hit.title, "snippet_only"
        text = text[:20_000]
        digest = hashlib.sha256(squash(text).encode()).hexdigest()
        if any(hashlib.sha256(squash(s.text).encode()).hexdigest() == digest for s in run.sources):
            self.log(run, "dedupe", f"same content as an earlier source: {hit.url}")
            return 0
        source = Source(id=f"S{len(run.sources) + 1}", url=hit.url, title=title, text=text,
                        retrieved_at=retrieved or now(), published=hit.published, read_level=level,
                        fetch_error=error, subquestions=[index])
        run.sources.append(source)
        self.extract(run, budget, source)
        return 1

    def extract(self, run: Run, budget: Budget, source: Source) -> None:
        if budget.limits["llm"] - budget.used["llm"] <= RESERVED_LLM_CALLS:
            raise BudgetExceeded("remaining model calls are reserved for the report")
        user = f"{as_data('question', run.request.question)}\n{as_data('page', source.text)}"
        try:
            found = self.ask(run, budget, "extract", prompts.EXTRACT, user, Excerpts).excerpts
        except ProviderError as e:
            self.log(run, "extract", f"skipped {source.id}: {e}")
            return
        raw = squash(source.text)
        for excerpt in found:
            if squash(excerpt) not in raw:
                excerpt = html.unescape(excerpt)  # the model saw < and > escaped
            excerpt = excerpt.strip()[:600]
            if len(excerpt) >= 20 and squash(excerpt) in raw:  # reject invented quotes
                run.evidence.append(Evidence(id=f"E{len(run.evidence) + 1}", source_id=source.id, excerpt=excerpt))
            else:
                self.log(run, "extract", f"rejected an excerpt not found in {source.id}")

    def synthesize(self, run: Run, budget: Budget) -> Draft:
        evidence = "\n".join(as_data(f"evidence_{e.id}", e.excerpt) for e in run.evidence)
        user = f"{as_data('question', run.request.question)}\n{evidence}"
        return self.ask(run, budget, "synthesize", prompts.SYNTHESIZE, user, Draft)

    def check(self, run: Run, budget: Budget, draft: Draft) -> list[Claim]:
        known = {e.id: e.excerpt for e in run.evidence}
        claims = [Claim(text=strip_links(c.text), evidence_ids=[i for i in c.evidence_ids if i in known],
                        reason="no valid evidence cited") for c in draft.claims]
        checkable = [c for c in claims if c.evidence_ids]
        if not checkable:
            return claims
        user = "\n".join(
            as_data(f"claim_{n}", c.text) + "\n" + "\n".join(as_data("excerpt", known[i]) for i in c.evidence_ids)
            for n, c in enumerate(checkable))
        try:
            verdicts = {v.claim: v for v in self.ask(run, budget, "check", prompts.CHECK, user, Verdicts).verdicts}
        except (ProviderError, BudgetExceeded) as e:
            self.log(run, "check", f"support check did not run: {e}")
            verdicts = {}
        for n, claim in enumerate(checkable):
            v = verdicts.get(n)
            # Fail closed: a claim with no verdict is never shown as a finding.
            claim.verdict, claim.reason = (v.verdict, v.reason) if v else ("unsupported", "not checked")
        return claims
