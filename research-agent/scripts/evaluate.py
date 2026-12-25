"""Score the agent on a fixed question set.  python scripts/evaluate.py [--demo] [--limit N]

citation_validity: share of cited evidence ids that exist and whose excerpt is in the stored source.
evidence_coverage: share of claims the support check marked 'supported'.
The checker is itself a model, so spot-check claims by hand. Usefulness is left blank for you to rate 1-5."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from research_agent.agent import squash  # noqa: E402
from research_agent.config import get_settings  # noqa: E402
from research_agent.factory import make_agent  # noqa: E402
from research_agent.models import Constraints, ResearchRequest, Run  # noqa: E402


def score(run: Run) -> dict:
    claims = (run.report.findings + run.report.unverified) if run.report else []
    sources = {s.id: s for s in run.sources}
    evidence = {e.id: e for e in run.evidence}
    cited = [i for c in claims for i in c.evidence_ids]
    valid = [i for i in cited if i in evidence
             and squash(evidence[i].excerpt) in squash(sources[evidence[i].source_id].text)]
    return {"status": run.status, "claims": len(claims),
            "citation_validity": len(valid) / len(cited) if cited else None,
            "evidence_coverage": len(run.report.findings) / len(claims) if claims else None,
            "usefulness_1_to_5": None, **run.usage}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--demo", action="store_true")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--input-price", type=float, help="USD per million input tokens (check the pricing page)")
    p.add_argument("--output-price", type=float, help="USD per million output tokens")
    p.add_argument("--search-price", type=float, help="USD per 1000 searches")
    a = p.parse_args()
    lines = (ROOT / "eval" / "questions_v1.jsonl").read_text().splitlines()[: a.limit]
    results = []
    for line in lines:
        item = json.loads(line)
        agent = make_agent(get_settings(), a.demo)
        run = agent.research(ResearchRequest(question=item["question"], constraints=Constraints(depth="quick")))
        row = {"id": item["id"], **score(run)}
        if None not in (a.input_price, a.output_price, a.search_price):
            row["cost_usd"] = round((row.get("input_tokens", 0) * a.input_price
                                     + row.get("output_tokens", 0) * a.output_price) / 1e6
                                    + row.get("web_searches", 0) * a.search_price / 1000, 4)
        results.append(row)
        print(json.dumps(row))
    out = ROOT / "eval" / ("results_demo.json" if a.demo else "results.json")
    out.write_text(json.dumps({"demo": a.demo, "rows": results}, indent=2))
    print(f"saved {out}")


if __name__ == "__main__":
    main()
