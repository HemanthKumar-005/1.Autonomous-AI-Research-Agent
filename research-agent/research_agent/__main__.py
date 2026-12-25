"""CLI: python -m research_agent "question" [--demo]"""
import argparse

from .config import get_settings
from .factory import make_agent
from .models import Constraints, ResearchRequest
from .storage import Store


def main() -> int:
    p = argparse.ArgumentParser(prog="research_agent")
    p.add_argument("question")
    p.add_argument("--depth", choices=["quick", "standard"], default="standard")
    p.add_argument("--domain", action="append", default=[])
    p.add_argument("--max-words", type=int, default=700)
    p.add_argument("--demo", action="store_true", help="offline, invented data, no key needed")
    p.add_argument("--trace", action="store_true")
    a = p.parse_args()
    settings = get_settings()
    store = Store(settings.db_path)
    request = ResearchRequest(question=a.question, constraints=Constraints(
        depth=a.depth, domains=a.domain, max_words=a.max_words))
    run = make_agent(settings, a.demo, store.save).research(request)
    if a.demo:
        print("DEMO MODE: all sources and findings below are invented.\n")
    print(run.report.markdown if run.report else f"Run failed: {run.error}")
    if a.trace:
        print("\n".join(f"{e.at:%H:%M:%S} {e.step:8} {e.detail}" for e in run.events))
    print(f"\nrun id: {run.id}\nusage: {run.usage}")
    return 0 if run.status == "completed" else 1


raise SystemExit(main())
