"""HTTP API. Run with: uvicorn research_agent.api:app
No authentication: keep it on localhost."""
import os
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse

from .config import get_settings
from .factory import make_agent
from .models import ResearchRequest, Run
from .storage import Store


def create_app(settings=None, demo: bool | None = None) -> FastAPI:
    settings = settings or get_settings()
    demo = os.environ.get("DEMO") == "1" if demo is None else demo
    store = Store(settings.db_path)
    make_agent(settings, demo)  # fail at startup if the key is missing
    app = FastAPI(title="Research agent")

    def agent():  # one per request: usage counters are per run
        return make_agent(settings, demo, store.save)

    def load(run_id: str) -> Run:
        run = store.get(run_id)
        if not run:
            raise HTTPException(404, "run not found")
        return run

    @app.get("/")
    def home():
        return FileResponse(Path(__file__).parent / "static" / "index.html")

    @app.post("/runs", status_code=201)
    def create(request: ResearchRequest):
        """Makes the plan only, so you can read it before spending on research."""
        worker = agent()
        run = worker.plan(worker.new_run(request))
        if run.status == "failed":
            raise HTTPException(502, run.error)
        return {"id": run.id, "status": run.status, "plan": run.plan, "demo": demo}

    @app.post("/runs/{run_id}/execute", status_code=202)
    def execute(run_id: str, tasks: BackgroundTasks):
        load(run_id)
        run = store.claim_for_execution(run_id)
        if not run:
            raise HTTPException(409, "run is not waiting to be executed")
        tasks.add_task(agent().execute, run)
        return {"id": run.id, "status": "running"}

    @app.get("/runs")
    def list_runs():
        return store.recent()

    @app.get("/runs/{run_id}")
    def get_run(run_id: str) -> Run:
        return load(run_id)

    @app.get("/runs/{run_id}/report", response_class=PlainTextResponse)
    def report(run_id: str):
        run = load(run_id)
        if not run.report:
            raise HTTPException(409, f"no report yet (status: {run.status})")
        return run.report.markdown

    return app


def __getattr__(name):  # build the app only when a server asks for it
    if name == "app":
        return create_app()
    raise AttributeError(name)
