"""Run-local parameter corrections: fake providers, real task/checkpoint plumbing."""

import json

import pytest
from pydantic import ValidationError

from mavo.adaptive import AdaptiveState, Decision, argument_preview, fingerprint
from tests.test_actions import action_env  # noqa: F401 - shared pytest fixture
from tests.test_adaptive import latest
from tests.test_desk import Desk, at
from tests.test_desk_cases import done, scripted


def attempt(state, call, outcome):
    selected, key = state.begin(call, write=True)
    state.result(call, selected, key, outcome, write=True)
    return key


def correction(key, title="Pack passport", tool="tasks.create"):
    return Decision(
        tool=tool, args={"title": title}, replaces=key, why="Supply the required task title"
    )


def test_successful_correction_resolves_only_its_linked_failure_and_survives_reload():
    state = AdaptiveState()
    failed = attempt(state, Decision(tool="tasks.create", args={}), "refused")
    state = AdaptiveState(json.loads(json.dumps(state.value)))
    successful = attempt(state, correction(failed), "done")
    assert state.value["writes"] == {failed: "superseded", successful: "done"}
    assert state.finish({"summary": "Task created"}, has_evidence=False).status == "completed"
    assert state.value["events"][-2]["kind"] == "tool_result"
    assert any(e["kind"] == "action_corrected" for e in state.value["events"])
    # Reading the original refusal receipt again cannot reopen a resolved failure.
    state.sync_receipts(
        [{"id": "a1", "fingerprint": failed, "operation": "tasks.create", "status": "failed"}]
    )
    assert state.value["writes"][failed] == "superseded"


def test_unrelated_success_cannot_hide_a_failed_action():
    state = AdaptiveState()
    attempt(state, Decision(tool="tasks.create", args={}), "refused")
    attempt(state, Decision(tool="tasks.create", args={"title": "Something else"}), "done")
    assert state.finish({"summary": "Done"}, has_evidence=False).status == "partial"


def test_noncompleted_receipt_cannot_emit_a_successful_correction_event():
    state = AdaptiveState()
    failed = attempt(state, Decision(tool="tasks.create", args={}), "refused")
    call = correction(failed)
    selected, key = state.begin(call, write=True)
    state.result(call, selected, key, "done", write=True, resolve=False)
    state.sync_receipts(
        [{"id": "preview", "fingerprint": key, "operation": "tasks.create", "status": "previewed"}]
    )
    assert state.value["writes"][failed] == "refused"
    assert not any(e["kind"] == "action_corrected" for e in state.value["events"])


@pytest.mark.parametrize(
    "status", ["completed", "pending", "executing", "unknown", "denied", "cancelled"]
)
def test_unsafe_receipts_cannot_be_replaced(status):
    state = AdaptiveState()
    failed = attempt(state, Decision(tool="tasks.create", args={}), "refused")
    state.sync_receipts(
        [{"id": "a1", "fingerprint": failed, "operation": "tasks.create", "status": status}]
    )
    with pytest.raises(ValueError, match="safely rejected|reconciliation"):
        state.begin(correction(failed), write=True)


def test_correction_cannot_switch_tool_reuse_arguments_or_run_forever():
    state = AdaptiveState()
    original = Decision(tool="tasks.create", args={"title": "original"})
    key = attempt(state, original, "refused")
    with pytest.raises(ValueError, match="safely rejected"):
        state.begin(correction(key, tool="gmail.send"), write=True)
    with pytest.raises(ValueError, match="safely rejected"):
        state.begin(correction(key, title="original"), write=True)
    for i in range(3):
        key = attempt(state, correction(key, title=f"corrected {i}"), "refused")
    with pytest.raises(ValueError, match="ceiling"):
        state.begin(correction(key, title="fourth"), write=True)
    with pytest.raises(ValidationError):
        Decision(tool="tasks.create", replaces=key)


def test_interrupted_correction_keeps_its_idempotent_intention():
    state = AdaptiveState()
    failed = attempt(state, Decision(tool="tasks.create", args={}), "refused")
    call = correction(failed)
    _, key = state.begin(call, write=True)
    restored = AdaptiveState(json.loads(json.dumps(state.value)))
    _, recovered = restored.begin(call, write=True)
    assert recovered == key
    assert restored.value["attempts"][key]["replaces"] == failed


def test_sensitive_fields_are_not_copied_to_parameter_change_cards():
    assert argument_preview(
        {
            "start": "2026-12-01T10:00:00+05:30",
            "password": "secret",
            "body": "Private mail body",
            "shell": "do not display",
            "value": "password input",
        }
    ) == {"start": "2026-12-01T10:00:00+05:30"}


@pytest.mark.parametrize("status", ["unknown", "pending", "denied"])
def test_uncertain_or_declined_receipt_stops_the_loop_without_more_model_calls(
    client, auth, monkeypatch, status
):
    from mavo.database import ActionRequest

    desk = Desk(client, auth, monkeypatch, ["tasks.create"], sources=())

    async def execute(action_id):
        with desk.runtime.factory() as session:
            row = session.get(ActionRequest, action_id)
            row.status = status
            session.commit()
        return {"id": action_id, "status": status}

    monkeypatch.setattr(desk.runtime.actions, "maybe_execute", execute)
    result = desk.run(
        scripted(
            {"tool": "tasks.create", "args": {"title": "Pack passport"}},
            done("Done"),
        ),
        direct="Create packing task",
        adaptive=True,
    )
    assert latest(desk)[0] == "needs_you", result
    assert len(desk.prompts) == 1 and len(desk.made) == 1


def test_provider_rejection_can_be_corrected_with_authoritative_receipts(action_env, monkeypatch):
    from sqlalchemy import select

    from mavo.database import ActionRequest, CrewInstance
    from mavo.google_actions import GoogleActions

    client, auth, engine, provider = action_env
    desk = Desk(client, auth, monkeypatch, ["tasks.create"], sources=())
    with desk.runtime.factory() as session:
        session.get(CrewInstance, desk.crew_id).permissions = ["model:invoke", "google:tasks:write"]
        session.commit()
    client.put(
        "/api/v1/action-policies",
        headers=auth,
        json={
            "operation": "tasks.create",
            "crew_id": desk.crew_id,
            "rule": {"enabled": True, "mode": "unrestricted"},
        },
    ).raise_for_status()
    monkeypatch.setattr(engine, "propose", GoogleActions.propose.__get__(engine))
    monkeypatch.setattr(engine, "maybe_execute", GoogleActions.maybe_execute.__get__(engine))
    first = {"tool": "tasks.create", "args": {"title": "Pack passport"}}
    fixed = correction(fingerprint(first["tool"], first["args"]), title="Pack passport for trip")
    decisions = iter([first, fixed.model_dump(exclude_none=True), done("Packing task created")])

    def brain(_):
        decision = next(decisions)
        provider["conflict"] = decision is first
        return decision

    result = desk.run(brain, direct="Create packing task", adaptive=True)
    assert latest(desk)[0] == "done", result
    with desk.runtime.factory() as session:
        receipts = session.scalars(
            select(ActionRequest).where(ActionRequest.crew_id == desk.crew_id)
        ).all()
        assert sorted(r.status for r in receipts) == ["completed", "failed"]
    assert len(provider["writes"]) == 2
    assert list(latest(desk)[1][-1]["adaptive"]["writes"].values()) == ["superseded", "done"]


def test_model_sees_rejection_corrects_task_and_completes_without_rewriting_access(
    client, auth, monkeypatch
):
    desk = Desk(client, auth, monkeypatch, ["tasks.create"], sources=())
    bad = {"tool": "tasks.create", "args": {}}
    fixed = correction(fingerprint("tasks.create", {})).model_dump(exclude_none=True)
    from mavo.database import CrewInstance

    with desk.runtime.factory() as session:
        owner = session.get(CrewInstance, desk.crew_id)
        before = (owner.permissions, owner.configuration_plan)
    result = desk.run(
        scripted(bad, fixed, done("Packing task created")),
        direct="Create packing task",
        adaptive=True,
    )
    assert latest(desk)[0] == "done", result
    assert desk.made == [("tasks.create", {"title": "Pack passport"})]
    assert "ACTION FEEDBACK" in desk.prompts[1] and '"safe_to_replace": true' in desk.prompts[1]
    state = latest(desk)[1][-1]["adaptive"]
    assert list(state["writes"].values()) == ["superseded", "done"]
    assert any(e["kind"] == "action_corrected" for e in state["events"])
    thoughts = latest(desk)[1][-1]["thinking"]
    assert next(t for t in thoughts if t.get("correction"))["correction"]["resolved"]
    with desk.runtime.factory() as session:
        owner = session.get(CrewInstance, desk.crew_id)
        assert (owner.permissions, owner.configuration_plan) == before


def test_failed_correction_remains_partial(client, auth, monkeypatch):
    desk = Desk(client, auth, monkeypatch, ["tasks.create"], sources=())
    bad = {"tool": "tasks.create", "args": {}}
    fixed = correction(fingerprint("tasks.create", {}), title="").model_dump(exclude_none=True)
    result = desk.run(
        scripted(bad, fixed, done("Done")), direct="Create packing task", adaptive=True
    )
    assert latest(desk)[0] == "needs_you" and "Partial outcome" in result
    assert desk.made == []


def test_old_receipt_does_not_complete_a_revised_step_with_the_same_id(client, auth, monkeypatch):
    desk = Desk(client, auth, monkeypatch, ["tasks.create"], sources=())

    def call(title, reason):
        return {
            "tool": "tasks.create",
            "args": {"title": title},
            "strategy": {
                "reason": reason,
                "steps": [{"id": "task", "title": title, "tool": "tasks.create"}],
            },
        }

    changed = call("Book cab", "The user also requested a separate cab task")
    result = desk.run(
        scripted(
            call("Pack passport", "First task"),
            {"tool": "plan.update", "args": changed.pop("strategy")},
            changed,
            done("Both tasks created"),
        ),
        direct="Create passport and cab tasks",
        adaptive=True,
    )
    assert latest(desk)[0] == "done", result
    assert len(desk.made) == 2


def test_calendar_arguments_can_be_corrected_only_to_a_checked_interval(client, auth, monkeypatch):
    desk = Desk(client, auth, monkeypatch, ["calendar.create"], sources=("calendar",))
    bad = {"summary": "Travel planning", "start": at(15, 30), "end": at(17)}
    good = {**bad, "end": at(16)}
    result = desk.run(
        scripted(
            {
                "tool": "find_free_times",
                "args": {"offered": [{"start": at(15, 30), "end": at(16)}]},
            },
            {"tool": "calendar.create", "args": bad},
            {
                "tool": "calendar.create",
                "args": good,
                "replaces": fingerprint("calendar.create", bad),
                "why": "Keep the checked thirty-minute interval, not an unchecked ninety minutes",
            },
            done("Travel block added at the checked time"),
        ),
        direct="Add a thirty-minute planning block at 3:30PM",
        adaptive=True,
    )
    assert latest(desk)[0] == "done", result
    assert desk.made == [("calendar.create", good)]
    state = latest(desk)[1][-1]["adaptive"]
    changes = [e for e in state["events"] if e["kind"] == "action_corrected"]
    assert len(changes) == 1
    assert changes[0]["before"]["end"] == at(17) and changes[0]["after"]["end"] == at(16)
