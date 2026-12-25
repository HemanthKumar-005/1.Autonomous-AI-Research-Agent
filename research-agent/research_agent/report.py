"""Code, not the model, assembles the report and its reference list."""
from .models import Claim, Disagreement, Draft, Report, Run
from .safety import one_line, strip_links


def build_report(run: Run, draft: Draft, claims: list[Claim], notes: list[str]) -> Report:
    source_of = {e.id: e.source_id for e in run.evidence}

    def cite(ids: list[str]) -> str:
        return "".join(f"[{s}]" for s in sorted({source_of[i] for i in ids}, key=lambda s: int(s[1:])))

    # Word limit: keep whole claims, never cut a sentence away from its citation.
    words, kept, dropped = 0, [], 0
    for claim in claims:
        words += len(claim.text.split())
        if words <= run.request.constraints.max_words:
            kept.append(claim)
        else:
            dropped += 1
    if dropped:
        notes = notes + [f"{dropped} claim(s) left out to respect the word limit."]

    findings = [c for c in kept if c.verdict == "supported"]
    unverified = [c for c in kept if c.verdict != "supported"]
    # The summary can only repeat claims that passed the check.
    picked = [claims[i] for i in draft.summary_claims if 0 <= i < len(claims)]
    summary = [c for c in picked if c in findings][:3] or findings[:3]
    disagreements = [Disagreement(text=strip_links(d.text), evidence_ids=[i for i in d.evidence_ids if i in source_of])
                     for d in draft.disagreements]
    disagreements = [d for d in disagreements if d.evidence_ids]

    snippets = [s.id for s in run.sources if s.read_level == "snippet_only"]
    if snippets:
        notes = notes + [f"Only a search snippet was read for: {', '.join(snippets)}."]
    if (run.request.constraints.date_from or run.request.constraints.date_to) and any(not s.published for s in run.sources):
        notes = notes + ["Some sources show no date, so the date range could not be checked for them."]
    if not findings:
        notes = ["No claim could be verified from the sources retrieved."] + notes

    def bullets(items: list[str]) -> str:
        return "\n".join(f"- {i}" for i in items) or "- None."

    cited = {source_of[i] for c in kept for i in c.evidence_ids}
    cited |= {source_of[i] for d in disagreements for i in d.evidence_ids}
    references = [f"[{s.id}] {one_line(s.title)} - <{s.url.replace('>', '%3E')}> (retrieved {s.retrieved_at:%Y-%m-%d %H:%M} UTC"
                  f"{', snippet only' if s.read_level == 'snippet_only' else ''})"
                  for s in run.sources if s.id in cited]
    markdown = "\n\n".join([
        f"# {one_line(run.request.question)}",
        "## Executive summary", bullets([f"{c.text} {cite(c.evidence_ids)}" for c in summary]),
        "## Findings", bullets([f"{c.text} {cite(c.evidence_ids)}" for c in findings]),
        "## Not verified", bullets([f"({c.verdict}) {c.text} {cite(c.evidence_ids) if c.evidence_ids else '[no evidence]'}"
                                    for c in unverified]),
        "## Disagreements", bullets([f"{d.text} {cite(d.evidence_ids)} (not separately checked)" for d in disagreements]),
        "## Uncertainties", bullets(notes),
        "## References", bullets(references),
    ])
    return Report(summary=[c.text for c in summary], findings=findings, unverified=unverified,
                  disagreements=disagreements, uncertainties=notes, markdown=markdown)
