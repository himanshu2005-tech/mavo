"""Real local HTML + Chromium + Mavo controls. No network services or model credits."""

import asyncio
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from mavo.crew_composition import dispatch, set_composition, worker_for
from mavo.crew_workers import action_history_json, action_memo, parse_checkpoint
from mavo.database import ActionRequest, CrewAgent, TaskRun
from mavo.desktop_actions import installed_browsers
from tests.browser_agent.harness import Web, agent
from tests.test_actions import action_env  # noqa: F401
from tests.test_complex_browser_runtime import complex_check  # noqa: F401
from tests.test_crew_v2 import composition, seed, spec
from tests.test_tasks import wait

FIXTURES = Path(__file__).parent / "browser_agent" / "fixtures"
HOST = "complex-fixture.mavo.test"


def fixture_web():
    web = Web()

    def respond(method, path, query, body):
        if method != "GET":
            return None
        files = {
            "/jobs": "complex-jobs.html",
            "/form": "crowded-enquiry.html",
            "/nested": "nested-controls.html",
            "/crowded-enquiry.html": "crowded-enquiry.html",
            "/dense": "dense-records.html",
        }
        if path not in files:
            return None
        return 200, "text/html; charset=utf-8", (FIXTURES / files[path]).read_text(encoding="utf-8")

    web.site(HOST, respond)
    return web


browser_test = pytest.mark.skipif(not installed_browsers(), reason="Chromium is not installed")


@browser_test
def test_paginated_delayed_jobs_filters_duplicates_and_untrusted_advert():
    async def work():
        web = fixture_web()
        async with agent(web, domains=[HOST]) as (a, desktop):
            await a.open(f"https://{HOST}/jobs")
            read = await a.read()
            assert read["dialogs"]
            await a.click(read, "Close notice", "button")
            unique, all_rows = set(), []
            for page in (1, 2, 3):
                if page > 1:
                    moved = await a.do("browser.navigate", goal=f"Jobs page {page}")
                    assert moved["navigation"]["reached"]
                await desktop.page.wait_for_function(
                    "document.getElementById('loading').textContent === 'Loaded'"
                )
                read = await a.read()
                table = read["tables"][0]
                assert table["headers"][:3] == ["Company", "Role", "Status"]
                assert table["coverage"]["returned_rows"] == 2
                filtered = await a.read(
                    table_ref=table["ref"],
                    filters=[
                        {
                            "column": "Status",
                            "operator": "equals",
                            "value": "Open For Applications",
                        }
                    ],
                )
                rows = filtered["tables"][0]["rows"]
                all_rows.extend(rows)
                unique.update((row[0], row[1]) for row in rows)
                assert all(row[2] == "Open For Applications" for row in rows)
            assert len(all_rows) == 4 and len(unique) == 3
            assert not await desktop.page.evaluate("!!window.wrongMenu")
            assert all(host == HOST and method == "GET" for method, host, _ in web.requests)

    asyncio.run(work())


@browser_test
@pytest.mark.parametrize("embedded", [False, True])
def test_crowded_form_and_embedded_frame_require_valid_input_and_explicit_submit(embedded):
    async def work():
        web = fixture_web()
        async with agent(web, domains=[HOST]) as (a, desktop):
            await a.open(f"https://{HOST}/{'nested' if embedded else 'form'}")
            if embedded:
                await desktop.page.frame_locator("iframe").locator("form").wait_for()
            read = await a.read()
            await a.fill(read, "Booking reference", "123")
            read = await a.read()
            await a.click(read, "Check booking status", "button")
            target = desktop.page.frames[1] if embedded else desktop.page
            assert await target.evaluate("window.submitted || 0") == 0
            read = await a.read()
            await a.fill(read, "Booking reference", "1234567890")
            assert await target.evaluate("window.submitted || 0") == 0
            read = await a.read()
            await a.click(read, "Check booking status", "button")
            read = await a.read()
            assert "Synthetic status for 1234567890: Confirmed" in read["text"]
            assert await target.evaluate("window.submitted") == 1
            if embedded:
                await a.fill(read, "Region", "South")
                assert await desktop.page.locator("#host input").input_value() == "South"
            assert all(method == "GET" and host == HOST for method, host, _ in web.requests)

    asyncio.run(work())


@browser_test
def test_parent_permission_does_not_expand_to_third_party_frame_text():
    async def work():
        web = fixture_web()
        web.site(
            HOST,
            lambda *args: (
                200,
                "text/html",
                '<h1>Parent</h1><iframe src="https://foreign-fixture.test/child"></iframe>',
            ),
        )
        web.site(
            "foreign-fixture.test",
            lambda *args: (
                200,
                "text/html",
                "<p>THIRD_PARTY_SECRET_MARKER</p>"
                '<iframe srcdoc="&lt;p&gt;NESTED_SECRET_MARKER&lt;/p&gt;"></iframe>',
            ),
        )
        async with agent(web, domains=[HOST]) as (a, desktop):
            await a.open(f"https://{HOST}/parent")
            await desktop.page.frame_locator("iframe").locator("p").first.wait_for()
            read = await a.read()
            assert "THIRD_PARTY_SECRET_MARKER" not in read["text"]
            assert "NESTED_SECRET_MARKER" not in read["text"]
            assert read["coverage"]["frame_texts_omitted"] >= 1

    asyncio.run(work())


@browser_test
def test_dense_unicode_table_uses_structured_filtering_instead_of_clipped_body_text():
    async def work():
        web = fixture_web()
        async with agent(web, domains=[HOST]) as (a, desktop):
            await a.open(f"https://{HOST}/dense")
            read = await a.read()
            table = read["tables"][0]
            assert table["headers"][0] == "Company / நிறுவனம்"
            found = await a.read(
                table_ref=table["ref"],
                row_limit=100,
                filters=[
                    {
                        "column": "Status",
                        "operator": "equals",
                        "value": "Open For Applications",
                    }
                ],
            )
            filtered = found["tables"][0]
            assert len(filtered["rows"]) == 22
            assert {row[1] for row in filtered["rows"]} == {
                f"Engineering Intern {i}" for i in range(0, 240, 11)
            }
            assert not filtered["coverage"]["more_matching_rows"]
            assert not filtered["coverage"]["extraction_truncated"]
            assert all("₹25,000" in row[3] and "சென்னை" in row[3] for row in filtered["rows"])

    asyncio.run(work())


def test_action_history_preserves_coverage_and_never_slices_json_or_mutates_receipts():
    result = {
        "url": f"https://{HOST}/jobs",
        "title": "Jobs",
        "content_hash": "snapshot-1",
        "view": "row data " * 100,
        "coverage": {"all_pages_checked": False},
        "tables": [
            {
                "ref": "e37",
                "headers": ["Role", "Status"],
                "rows": [["Intern", "Open"]],
                "coverage": {"output_budget_truncated": False, "other_pages_checked": False},
            }
        ],
    }
    original = deepcopy(result)
    full = action_memo(
        SimpleNamespace(operation="browser.read", status="completed", error=None, result=result),
        14000,
    )
    assert full["result"]["coverage"] == result["coverage"]
    assert full["result"]["table_summaries"][0]["rows_in_snapshot"] == 1
    assert full["result"]["view_truncated"] is False
    clipped = action_memo(
        SimpleNamespace(operation="browser.read", status="completed", error=None, result=result), 20
    )
    assert clipped["result"]["view_truncated"] is True
    encoded = action_history_json([full, {"result": "old" * 20000}], limit=3000)
    decoded = json.loads(encoded)
    assert len(encoded) <= 3000 and decoded["omitted_history"] == 1
    assert decoded["items"][0] == full and result == original
    oversized = json.loads(action_history_json([{"result": "x" * 10000}], limit=500))
    assert oversized["context_error"] and not oversized["items"]
    for legacy_tables in (None, {}, [None]):
        legacy = SimpleNamespace(
            operation="browser.read",
            status="completed",
            error=None,
            result={"view": "A legacy page read", "tables": legacy_tables},
        )
        assert action_memo(legacy, 100)["result"]["table_summaries"] == []


def test_literal_newline_normalization_is_lossless_not_completion_of_broken_actions():
    raw = (
        '{"state":"wait_for_next_review","summary":"First line\nSecond line\tTabbed","actions":[]}'
    )
    assert parse_checkpoint(raw, {}).summary == "First line\nSecond line\tTabbed"
    for invalid in (
        '{"state":"continue","summary":"incomplete',
        '{"state":"continue","summary":"read", "actions":[{"operation":"browser.click",',
        '{"state":"wait_for_next_review","summary":"NUL\x00bad"}',
    ):
        with pytest.raises(ValidationError):
            parse_checkpoint(invalid, {"browser.click": {}})


@browser_test
@pytest.mark.parametrize("coarse_plan", [False, True])
def test_real_html_worker_recovers_invalid_json_without_replaying_and_hands_off_to_critic(
    action_env, complex_check, monkeypatch, coarse_plan
):
    import mavo.desktop_actions as desktop_module

    client, auth, engine, _ = action_env
    runtime = client.app.state.crew_runtime
    operations = ["browser.open", "browser.read", "browser.click", "browser.navigate"]
    for operation in operations:
        response = client.put(
            "/api/v1/action-policies",
            headers=auth,
            json={
                "operation": operation,
                "rule": {"enabled": True, "mode": "unrestricted"},
            },
        )
        assert response.status_code == 200
    original_host = desktop_module.public_host

    async def fixture_host(host):
        if host == HOST:
            return None
        return await original_host(host)

    monkeypatch.setattr(desktop_module, "public_host", fixture_host)

    class LocalBrowser(complex_check.FixtureBrowser):
        async def respond(self, route):
            parsed = urlsplit(route.request.url)
            if parsed.hostname != HOST or route.request.method != "GET" or parsed.path != "/jobs":
                self.blocked.append(route.request.method)
                return await route.abort()
            self.requests.append(parsed.path)
            await route.fulfill(
                content_type="text/html",
                body=(FIXTURES / "complex-jobs.html").read_text(encoding="utf-8"),
            )

    counts = {"scout": 0, "critic": 0}
    journal = [
        ("open", "browser.open"),
        ("read", "browser.read"),
        ("close", "browser.click"),
        ("read1", "browser.read"),
        ("page2", "browser.navigate"),
        ("read2", "browser.read"),
        ("page3", "browser.navigate"),
        ("read3", "browser.read"),
        ("report", "report"),
    ]
    if coarse_plan:
        # Saved failure shape: one over-broad click slot was consumed, but the reader
        # still needs more authorized reads/navigation before it can hand over evidence.
        journal = [
            ("open", "browser.open"),
            ("read", "browser.read"),
            ("all_pages", "browser.click"),
            ("inspect", "browser.read"),
            ("report", "report"),
        ]

    def action(operation, step, **arguments):
        return {"operation": operation, "plan_step": step, "arguments": arguments}

    async def chat(provider, model, messages, system=None, credential_id=None):
        if "REVIEW OUTCOME" in system:
            counts["critic"] += 1
            assert "River Labs" in json.dumps(messages) and "West Design" in json.dumps(messages)
            return json.dumps(
                {
                    "state": "wait_for_next_review",
                    "summary": "Three deduplicated open roles; closed roles excluded.",
                    "review_verdict": "pass",
                }
            )
        counts["scout"] += 1
        turn = counts["scout"]
        if turn == 2:
            return '{"state":"continue","summary":"cut off","actions":['
        if turn == 1:
            return json.dumps(
                {
                    "state": "continue",
                    "summary": "Read portal",
                    "strategy": {
                        "reason": "Inspect all three pages and review the actual rows",
                        "steps": [
                            {
                                "id": key,
                                "tool": tool,
                                "title": key,
                                "depends_on": [journal[i - 1][0]] if i else [],
                            }
                            for i, (key, tool) in enumerate(journal)
                        ],
                    },
                    "actions": [
                        action("browser.open", "open", url=f"https://{HOST}/jobs"),
                        action("browser.read", "read"),
                    ],
                }
            )
        with runtime.factory() as session:
            reads = list(
                session.scalars(
                    select(ActionRequest)
                    .where(
                        ActionRequest.operation == "browser.read",
                        ActionRequest.status == "completed",
                    )
                    .order_by(ActionRequest.created_at.desc())
                )
            )
            snapshots = [row.result for row in reads]
        if turn == 3:
            assert "mavo.checkpoint-repair" in json.dumps(messages)
            close = next(e for e in snapshots[0]["elements"] if e.get("name") == "Close notice")
            return json.dumps(
                {
                    "state": "continue",
                    "summary": "Dismiss notice",
                    "actions": [
                        action(
                            "browser.click",
                            "all_pages" if coarse_plan else "close",
                            ref=close["ref"],
                        ),
                        action("browser.read", "inspect" if coarse_plan else "read1"),
                    ],
                }
            )
        if turn in {4, 5}:
            page = turn - 2
            return json.dumps(
                {
                    "state": "continue",
                    "summary": "Read next page",
                    "actions": [
                        action("browser.navigate", f"page{page}", goal=f"Jobs page {page}"),
                        action("browser.read", "all_pages" if coarse_plan else f"read{page}"),
                    ],
                }
            )
        rows = {}
        for snapshot in snapshots:
            for table in snapshot.get("tables", []):
                for row in table["rows"]:
                    if row[2] == "Open For Applications":
                        rows[(row[0], row[1])] = row
        assert len(rows) == 3, json.dumps(
            {
                "turn": turn,
                "snapshots": [s.get("text", "")[-100:] for s in snapshots],
                "latest_message": messages[-1]["content"][-1600:],
            }
        )
        return json.dumps(
            {
                "state": "wait_for_next_review",
                "summary": "\n".join(f"{r[0]} — {r[1]} — {r[2]} — {r[3]}" for r in rows.values()),
                "evidence": [
                    {
                        "kind": "listing",
                        "url": f"https://{HOST}/jobs",
                        "title": r[1],
                        "quote": " ".join(r[:4]),
                    }
                    for r in rows.values()
                ],
            }
        )

    monkeypatch.setattr(runtime.router, "chat", chat)
    critic = spec("critic", planning_mode="adaptive", depends_on=["scout"], reviews="scout")
    critic.update(name="Outcome Steward", role="Evidence and quality review")
    with runtime.factory() as session:
        crew = seed(session)
        crew.max_model_calls = 10
        crew.permissions = ["model:invoke", *["action:" + op for op in operations]]
        set_composition(
            session,
            crew,
            composition(
                spec(
                    "scout",
                    planning_mode="adaptive",
                    actions=operations,
                    max_model_calls=8,
                    verification="source_evidence",
                ),
                critic,
            ),
        )
        runtime.actions.rules.inherit_requested(session, crew, operations)
        member = session.scalar(
            select(CrewAgent).where(CrewAgent.crew_id == crew.id, CrewAgent.key == "scout")
        )
        worker = worker_for(session, crew, member)
        owner, crew_id = worker.id, crew.id
        session.commit()
    fixture = LocalBrowser(engine.desktop, owner)
    client.portal.call(fixture.start)
    try:
        client.portal.call(dispatch, runtime, crew_id)
        with runtime.factory() as session:
            run_id = session.scalar(select(TaskRun.id).where(TaskRun.crew_id == crew_id))
        result = wait(client, auth, run_id)
        assert result["status"] == "done", result
        assert counts == {"scout": 6, "critic": 1}
        with runtime.factory() as session:
            operations_done = list(
                session.scalars(
                    select(ActionRequest.operation).where(
                        ActionRequest.status == "completed", ActionRequest.crew_id == owner
                    )
                )
            )
        assert operations_done.count("browser.open") == 1
        assert operations_done.count("browser.click") == 1
        assert operations_done.count("browser.navigate") == 2
        assert not fixture.blocked
    finally:
        client.portal.call(fixture.close)
