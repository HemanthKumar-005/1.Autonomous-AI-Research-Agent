# Autonomous research agent

Takes a question, plans the research, searches the web, extracts exact excerpts, writes claims that cite them,
checks each claim, and produces a report with sources.

**Status:** 20 automated tests pass using stand-in providers. It has **not yet completed a live run** with a real
API key, so treat the Anthropic integration as unproven. No quality, latency or cost figures exist yet.

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest

# Demo: no key, no cost, invented data
python -m research_agent "Does the demo method actually work?" --demo --trace

# Live
cp .env.example .env                 # Windows: copy .env.example .env
# put your key in .env, then:
python -m research_agent "How does SQLite WAL mode affect concurrency?" --depth quick --trace
```

Web UI: `uvicorn research_agent.api:app`, then open http://127.0.0.1:8000 (prefix with `DEMO=1` for demo mode).
In PowerShell: `$env:DEMO=1; uvicorn research_agent.api:app`.

Web search and web fetch may need to be enabled for your organisation in the Anthropic Console.

## Architecture

```mermaid
flowchart TD
    U[CLI / HTTP API] --> V[Validate request]
    V --> P[Plan]
    P --> S[Search]
    S --> F[Fetch and deduplicate]
    F --> E[Extract excerpts, verify they exist]
    E -->|evidence thin, max 2 rounds| S
    E --> Y[Synthesize claims citing evidence IDs]
    Y --> C[Check each claim]
    C --> R[Code builds report and references]
    B[(Budget: calls and time)] -.-> S & F & E & Y & C
    R --> DB[(SQLite: run, sources, trace)]
```

## API

| Method and path | Purpose |
|---|---|
| `POST /runs` | Create a run and its plan |
| `POST /runs/{id}/execute` | Run the research in the background |
| `GET /runs/{id}` | Status, plan, sources, evidence, trace, usage |
| `GET /runs/{id}/report` | Markdown report |
| `GET /runs` | Recent runs |

Sample request:

```bash
curl -X POST localhost:8000/runs -H 'content-type: application/json' \
  -d '{"question":"Does the demo method work?","constraints":{"depth":"quick","max_words":300}}'
```

Sample response (demo mode):

```json
{"id":"896c...","status":"planned","demo":true,
 "plan":{"subquestions":[{"question":"Does the method work?","queries":["demo plan query"]}]}}
```

## Design decisions

- **The model never supplies a URL.** It cites evidence IDs; code builds the references from stored sources.
- **Excerpts must appear in the source text**, or they are discarded.
- **Fail closed.** A claim without a "supported" verdict is listed as not verified.
- **One gateway for external calls** handles budget, timeout, retry and logging.
- **Time and model calls are held back** so a report can still be written when research hits a limit.
- **Explicit state machine** instead of a framework: easier to read and test.

## Evaluation

```bash
python scripts/evaluate.py --limit 2                      # add --demo to try it offline
```

Reports citation validity, evidence coverage, latency and token/search usage. Pass `--input-price`,
`--output-price` and `--search-price` for a cost estimate. Rate usefulness by hand.

## Known limitations

- A verified excerpt proves the page said it, not that it is true. The support checker is also a model and can err.
- Disagreements listed in the report are not separately checked.
- Prompt-injection defences reduce risk but do not remove it. A hostile page can still bias which text is picked.
- Fetching is done by Anthropic's tools, so robots.txt and private-address blocking are theirs, not this code's.
- PDFs and JavaScript-rendered pages may only be available as snippets, or not at all.
- Date filtering works only when a page's date can be read.
- Domain filtering keeps subdomains of the domains you give.
- The API has no authentication; keep it local. A server restart leaves an in-progress run marked `running`.
- Calls are sequential, so live runs may be slow and hit the time limit.
