# Learning guide

The goal: you can explain every decision, and you have changed the code yourself.

## 1. Words you need

| Term | Meaning here |
|---|---|
| Agent | A program where a model's output decides some next steps (what to search), inside limits set by code |
| Tool calling | The model uses an outside capability, such as web search |
| RAG / grounding | Giving the model retrieved text and making it answer from that |
| Schema validation | Rejecting model output that isn't the expected shape (Pydantic) |
| Prompt injection | Text in a web page that tries to give the model orders |
| Fail closed | When unsure, choose the safe result |
| Dependency injection | Passing the LLM and search objects in, so tests can pass fakes |

## 2. Read the code in this order (about 2-3 hours)

1. `models.py`: what data exists. Ask: which of these comes from the user, the model, or the web?
2. `providers/base.py`, then `fake.py`: the two interfaces.
3. `agent.py`: start at `research`, then `plan`, `execute`, and `call`.
4. `report.py`: why can't a made-up link get into the references?
5. `safety.py` and `budget.py`.
6. `tests/test_agent.py`: each test is a failure you might be asked about.
7. `providers/anthropic_provider.py`, `api.py`, `storage.py`.

Run `python -m research_agent "Does the demo method work?" --demo --trace` and match each trace line to the code.

## 3. Interview questions

Answer aloud first, then compare.

**How do you stop hallucinated citations?**
The model only picks evidence IDs. Unknown IDs are dropped, excerpts must exist in the page, and code writes the
URLs. This stops invented references, not wrong interpretations.

**Why a second model call to check claims?**
String matching shows a quote exists, not that it backs the claim. The checker sees only the claim and its
excerpts. It can still be wrong, so I would measure it against hand-labelled claims.

**How do you handle prompt injection?**
Layers: page text is marked as data with brackets escaped; the extraction call has no tools; output must match a
schema; quotes are verified; code builds links. It is reduced, not solved.

**Why not LangGraph?**
The flow is one line with one loop. Plain Python was easier to test. I'd reconsider for branching, pause and
resume, or parallel steps.

**What happens when an API fails?**
Temporary errors retry with backoff, and every attempt uses budget. Permanent ones don't retry. A failed fetch
falls back to a labelled snippet. If every search fails, the run fails with a reason.

**Why can't the agent loop forever?**
Follow-ups are capped at two rounds, and every external call must pass the budget.

**What would you change for production?**
Authentication, a job queue instead of in-process background tasks, parallel fetching, per-user spend limits,
metrics, and a bigger evaluation set.

**What is weak about your evaluation?**
Ten questions is small, citation validity is largely guaranteed by design, and coverage is judged by a model.
Human review is needed.

**Tell me about a bug.**
Slow research could use the whole time limit, leaving none to write the report. The fix holds back 30% of the
time. See `test_slow_research_still_leaves_time_for_a_report`. (This was found in code review during the build;
reproduce it yourself before telling it as your story.)

## 4. Exercises (this is where you learn)

1. Remove the excerpt check in `agent.py`, run the tests, see what fails, and put it back.
2. Comment out `keep_time_for_report` calls and watch the slow-research test.
3. Add a `GET /runs/{id}/sources` endpoint with a test.
4. Add a `--date-from` option to the command line.
5. Do a live run. Check five claims against their pages by hand and record how many the checker got right.
6. Fetch pages in parallel. What happens to the budget counter?
7. Add Tavily as a second `SearchProvider`.

## 5. Presenting it when job hunting

- Put it on GitHub (`git init`; check `.env` is not committed). Add a short recording of one good run and one
  failure.
- Be open that you built it with AI help, and show what you did on top: exercises, evaluation, fixes.
- A fair resume line **after** you've done a live run and can explain the code:
  "Built a Python/FastAPI research agent with verified citations, call and time limits, and failure-path tests."
- Add numbers only if you measured them yourself.
