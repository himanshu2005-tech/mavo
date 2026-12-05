"""Repair a specified producer-as-reviewer design through versioned local configuration.

Opt-in only. Does not run the Crew, grant access, change its schedule or call a model.
"""

import argparse
from copy import deepcopy
from pathlib import Path

import httpx
import psutil
from mavo.action_registry import READ_ACTIONS
from mavo.crew_composition import CrewComposition


def corrected(value):
    result = deepcopy(value)
    members = result["agents"]
    fixed = []
    for agent in list(members):
        writes = bool(set(agent.get("actions", [])) - READ_ACTIONS) or any(
            c.endswith((":write", ":send", ":modify")) for c in agent.get("capabilities", [])
        )
        if not agent.get("reviews") or not writes:
            continue
        agent["reviews"] = None
        fixed.append(agent["key"])
        if any(a.get("reviews") == agent["key"] for a in members):
            continue
        keys = {a["key"] for a in members}
        key = next((f"critic_{n}" for n in range(1, 9) if f"critic_{n}" not in keys), None)
        if key is None or len(members) >= 8:
            raise ValueError("This design needs a user-reviewed restructuring within its agent limit")
        members.append(
            {
                "key": key,
                "name": "Outcome Critic",
                "role": "Check planned changes before execution",
                "instructions": "Review the producer's plan and proposed changes against the "
                "Crew goal and supplied facts. Check required work, timing, conflicts, duplicates, "
                "and assumptions. Changes are held pending your review, not already executed: "
                "do not reject them merely because they are not in the account yet. Return "
                "pass for supported work or fix with precise, necessary corrections. Never "
                "perform changes or grant access yourself. Do not demand unrequested features.",
                "capabilities": ["model:invoke"],
                "actions": [],
                "route_id": agent.get("route_id"),
                "depends_on": [agent["key"]],
                "reviews": agent["key"],
                "completion_criteria": "Approve a supported plan or name concrete corrections. "
                "Distinguish proposals from verified execution.",
            }
        )
    if not fixed:
        raise ValueError("No producer-as-reviewer error found; configuration was not changed")
    result.setdefault("limits", {})["max_agents"] = max(
        result.get("limits", {}).get("max_agents", 8), len(members)
    )
    return CrewComposition.model_validate(result).model_dump(mode="json"), fixed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", required=True)
    parser.add_argument("--crew-id", required=True)
    args = parser.parse_args()
    target = (Path(__file__).resolve().parents[1] / "backend/.venv/Scripts/python.exe").resolve()
    candidates = {}
    for process in psutil.process_iter(["cmdline"]):
        command = process.info["cmdline"] or []
        if not command or "mavo.main" not in command or "--port" not in command:
            continue
        if Path(command[0]).resolve() != target:
            continue
        try:
            token = process.environ().get("MAVO_API_TOKEN")
            if token:
                candidates[int(command[command.index("--port") + 1])] = token
        except (psutil.AccessDenied, psutil.NoSuchProcess, ValueError):
            continue
    if len(candidates) != 1:
        raise RuntimeError("Exactly one running Mavo from this checkout is required")
    port, token = next(iter(candidates.items()))
    with httpx.Client(
        base_url=f"http://127.0.0.1:{port}/api/v1",
        headers={"Authorization": "Bearer " + token},
        trust_env=False,
        timeout=30,
    ) as client:
        response = client.get("/crew")
        response.raise_for_status()
        crew = next((c for c in response.json() if c["id"] == args.crew_id), None)
        if not crew or crew["runtime_state"] in {"working", "needs_input"}:
            raise RuntimeError("Choose an existing idle Crew; no running work will be interrupted")
        team, fixed = corrected(crew["configuration_plan"]["composition"])
        proposal = client.post("/configuration/proposals", json={
            "crew_id": crew["id"], "scope": "persistent",
            "reason": "Fix producer-as-reviewer design: preserve producer roles and saved access; "
            "add a separate read-only critic. No run or schedule changes.",
            "changes": {"composition": team},
        })
        proposal.raise_for_status()
        applied = client.post("/configuration/" + proposal.json()["id"] + "/apply")
        applied.raise_for_status()
        if applied.json()["status"] != "applied":
            raise RuntimeError("The versioned correction is deferred until active work finishes")
        response = client.get("/crew")
        response.raise_for_status()
        saved = next(c for c in response.json() if c["id"] == args.crew_id)
        for field in ("permissions", "schedule_time", "trigger_type", "review_interval_minutes"):
            if saved[field] != crew[field]:
                raise RuntimeError("Unexpected concurrent configuration change; inspect its history")
        print(f"Corrected {crew['name']}: {', '.join(fixed)} now produces; separate critic reviews. "
              "Saved access and schedule preserved. No run, model request or account action started.")


if __name__ == "__main__":
    main()
