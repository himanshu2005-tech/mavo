"""Live check of how agents work like people, in a disposable workspace.

Run with backend/.venv/Scripts/python.exe scripts/check-agent-life.py --live-airouter
(or --simulate first: no network, no credits).

What it checks, with a two-member news agent that plans its own steps:
1. Its setup test passes, and the steps it took become its routine (shown on the setup card).
2. A real run after it is given its SITUATION and its ROUTINE, finishes, and records what a
   normal run looks like (counts only, never the headlines).
3. Asked in its room about email it cannot read, it asks for just that read; Allow grants it
   (reading only) and starts the answer.

Only inference uses the network (AIRouter, request-capped). Headlines and mail are synthetic;
no real Google account, feed, browser or write tool is used. The saved AIRouter key is read
through DPAPI into memory only. The report has counts and pass/fail, never model text.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import secrets
import sys
import time
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock

import httpx
from fastapi.testclient import TestClient
from mavo.config import Settings
from mavo.credentials import MemoryCredentialStore
from mavo.database import CrewInstance, TaskRun, utcnow
from mavo.main import create_app
from mavo.schemas import CoordinatorDecision, CrewDraft
from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("daily", ROOT / "scripts" / "check-daily-agents.py")
daily = importlib.util.module_from_spec(spec)
spec.loader.exec_module(daily)


class Watched(daily.BoundedInference):
    """The same capped AIRouter transport, also noting (as yes/no only) what prompts carried."""

    def __init__(self, limit, simulate=False):
        super().__init__(limit, simulate)
        self.seen = {"situation": 0, "routine": 0, "normal_run": 0}

    async def handle_async_request(self, request):
        body = request.content.decode("utf-8", "ignore") if request.content else ""
        for mark, key in (("SITUATION (facts", "situation"), ("YOUR ROUTINE", "routine"),
                          ("A NORMAL RUN", "normal_run")):
            if mark in body:
                self.seen[key] += 1
        return await super().handle_async_request(request)


FEED = {
    "provider": "feeds",
    "items": [
        {"id": f"story-{n}", "title": title, "url": f"https://example.org/story-{n}"}
        for n, title in enumerate(
            [
                "City library opens free evening study spaces for students",
                "Local startup releases an open-source tool for farmers",
                "State announces new metro line connecting two tech parks",
                "University team builds a low-cost water sensor",
                "Regional rail adds late-night trains this festival season",
            ]
        )
    ],
}


def wait_for(client, runtime, crew_id, after=None, timeout=300):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with runtime.factory() as session:
            query = select(TaskRun).where(TaskRun.crew_id == crew_id)
            if after:
                query = query.where(TaskRun.created_at > after)
            run = session.scalar(query.order_by(TaskRun.created_at.desc()))
            if run and run.status != "running":
                return run.status, run.error, [s.get("repaired_from") for s in run.steps]
        time.sleep(0.5)
    raise AssertionError("The run did not finish in time")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live-airouter", action="store_true")
    mode.add_argument("--simulate", action="store_true")
    parser.add_argument("--max-calls", type=int, default=24, choices=range(1, 31))
    args = parser.parse_args()
    model, key = ("fixture-model", "fixture-key") if args.simulate else daily.saved_route()
    transport = Watched(args.max_calls, simulate=args.simulate)
    report = {"model": model, "inference": "simulated" if args.simulate else "live AIRouter",
              "data": "synthetic headlines and mail", "checks": []}

    def check(name, callback):
        began = transport.calls
        try:
            result = {"name": name, "status": "passed", **(callback() or {})}
        except (AssertionError, RuntimeError, httpx.HTTPError, KeyError) as exc:
            result = {"name": name, "status": "failed", "reason": str(exc)[:400]}
        result["requests"] = transport.calls - began
        report["checks"].append(result)
        print(json.dumps(result), flush=True)

    (ROOT / ".build").mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="agent-life-", dir=ROOT / ".build") as directory:
        settings = Settings(
            _env_file=None, recipes=False, first_run_in_background=False,
            data_dir=Path(directory), workers_enabled=False, require_login=False,
            api_token=secrets.token_urlsafe(32), max_model_output_tokens=4096,
        )
        app = create_app(settings, credentials=MemoryCredentialStore(), cloud_transport=transport)
        runtime = app.state.crew_runtime
        with TestClient(app) as client:
            client.headers["Authorization"] = "Bearer " + settings.api_token
            route = client.post("/api/v1/routes", json={
                "name": "Agent life check", "provider": "airouter", "model": model, "api_key": key,
            })
            route.raise_for_status()
            route_id = route.json()["id"]
            del key
            runtime.planner.google.status = lambda: {"signed_in": True, "capabilities": []}
            runtime.connectors.feeds.configure(["bbc-tech", "the-hindu"])
            runtime.connectors.read = AsyncMock(side_effect=lambda *_: deepcopy(FEED))
            # Its gather stage reads news through the feed reader itself (three_stage.py).
            runtime.connectors.feeds.read = AsyncMock(side_effect=lambda *_: deepcopy(FEED))
            runtime.google_pool.read = AsyncMock(return_value={"items": [
                {"id": "m1", "sender": "prof@college.example",
                 "subject": "Thesis draft deadline moved to Friday", "labels": ["INBOX"]}]})

            job = ("Every afternoon, give me a short news brief: technology and India first, "
                   "then a few other stories. Group by topic, with each headline's source. "
                   "These are synthetic test headlines; no tools are needed.")
            feeds = ["feeds:bbc-tech:read", "feeds:the-hindu:read"]
            draft = CrewDraft.model_validate({
                "name": "Afternoon Brief", "template_id": "research", "responsibilities": job,
                "route_id": route_id, "trigger_type": "interval", "review_interval_minutes": 1440,
                "max_model_calls": 8, "daily_call_limit": 60, "requested_notifications": True,
                "requested_connector_capabilities": feeds,
                "composition": {"agents": [
                    {"key": "reader", "name": "Headline Reader", "role": "Reader",
                     "instructions": "Pick the important new headlines from the feeds.",
                     "capabilities": feeds, "max_model_calls": 3, "planning_mode": "adaptive",
                     "completion_criteria": "A short list of the important headlines."},
                    {"key": "writer", "name": "Brief Writer", "role": "Writer",
                     "instructions": "Write the brief from the reader's list, grouped by topic.",
                     "capabilities": ["notifications:show"], "depends_on": ["reader"],
                     "max_model_calls": 3, "planning_mode": "adaptive",
                     "completion_criteria": "A short grouped brief with sources."},
                ], "limits": {"model_calls": 8}},
            })
            with runtime.factory() as session:
                crew = runtime.planner.apply_plan(
                    session, CoordinatorDecision(reply="fixture", crew_proposal=draft), None)
                session.commit()
                crew_id = crew.id

            def setup_test():
                response = client.post(f"/api/v1/crew/{crew_id}/access", json={
                    "route_id": route_id, "notifications": True,
                    "connector_capabilities": feeds})
                response.raise_for_status()
                first = response.json()["configuration_plan"].get("first_run", {})
                assert first.get("status") == "passed", first.get("message") or "not passed"
                with runtime.factory() as session:
                    plan = session.get(CrewInstance, crew_id).configuration_plan
                routines = plan.get("routines") or {}
                assert routines, "The test left no routine"
                return {"routine_steps": {k: len(v["steps"]) for k, v in routines.items()},
                        "shown_on_card": bool(first.get("routine"))}

            check("Setup test passes and leaves a routine", setup_test)

            def real_run():
                before = utcnow()
                seen = dict(transport.seen)
                client.post(f"/api/v1/crew/{crew_id}/run-now").raise_for_status()
                client.portal.call(runtime.work, crew_id)
                status, error, repaired = wait_for(client, runtime, crew_id, after=before)
                assert status == "done", error or status
                with runtime.factory() as session:
                    plan = session.get(CrewInstance, crew_id).configuration_plan
                shapes = {k: (v.get("shapes") or [{}])[-1] for k, v in plan["routines"].items()}
                assert any(s.get("sources") or s.get("words") for s in shapes.values())
                assert "City library" not in json.dumps(plan.get("routines")), "kept content"
                return {
                    "given_situation": transport.seen["situation"] > seen["situation"],
                    "given_routine": transport.seen["routine"] > seen["routine"],
                    "given_normal_run": transport.seen["normal_run"] > seen["normal_run"],
                    "repaired_steps": sum(1 for r in repaired if r),
                    "runs_on_routine": {k: v.get("runs") for k, v in plan["routines"].items()},
                    "shape": shapes,
                }

            check("A real run uses its situation and routine and learns its shape", real_run)

            def asks_for_access():
                item = client.post(f"/api/v1/crew/{crew_id}/asks", json={
                    "question": "Did my professor email me about the thesis deadline?"}).json()
                assert item.get("kind") == "access", f"answered as {item.get('kind')}"
                assert any("gmail" in n for n in item.get("needs") or []), item.get("needs")
                runtime.planner.google.status = lambda: {
                    "signed_in": True, "capabilities": ["gmail:read", "gmail:body"]}
                answered = client.post(f"/api/v1/crew/{crew_id}/asks/{item['id']}/allow").json()
                assert answered.get("kind") == "run", answered
                with runtime.factory() as session:
                    permissions = session.get(CrewInstance, crew_id).permissions
                assert any(p.startswith("google:gmail") for p in permissions)
                assert not any(p.endswith((":send", ":write", ":modify")) for p in permissions)
                return {"asked_for": item["needs"]}

            check("Asked about mail it can't read, it asks; Allow gives only reading",
                  asks_for_access)
            runtime.cancel(crew_id)
    report["requests"] = transport.calls
    report["tokens"] = transport.tokens
    out = ROOT / ".build" / ("agent-life-simulated.json" if args.simulate
                             else "agent-life-verification.json")
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Requests: {transport.calls}/{args.max_calls}, tokens: {transport.tokens}")
    sys.exit(0 if all(c["status"] == "passed" for c in report["checks"]) else 1)


if __name__ == "__main__":
    main()
