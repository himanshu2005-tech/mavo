"""Explicit local maintenance: remove Crew through the running app's authenticated API.

No credential is printed or written; accounts, routes and conversations are not deleted.
"""
import argparse
from pathlib import Path

import httpx
import psutil


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delete", action="store_true", required=True)
    parser.parse_args()
    candidates = []
    local_python=(Path(__file__).resolve().parents[1]/"backend/.venv/Scripts/python.exe").resolve()
    for process in psutil.process_iter(["name", "cmdline"]):
        args = process.info["cmdline"] or []
        if "-m" not in args or "mavo.main" not in args or "--port" not in args:
            continue
        if not args or Path(args[0]).resolve()!=local_python:
            continue  # Never target another checkout or another local Python service.
        try:
            token = process.environ().get("MAVO_API_TOKEN")
            port = int(args[args.index("--port")+1])
            if token:
                candidates.append((port,token))
        except (psutil.AccessDenied,psutil.NoSuchProcess,ValueError):
            continue
    if len({port for port,_ in candidates}) != 1:
        raise RuntimeError("One running Mavo workspace is required; nothing was deleted.")
    port, token = candidates[0]
    with httpx.Client(base_url=f"http://127.0.0.1:{port}/api/v1", headers={"Authorization":"Bearer "+token}, trust_env=False, timeout=30) as client:
        crews = client.get("/crew"); crews.raise_for_status()
        drafts = client.get("/crew-drafts"); drafts.raise_for_status()
        targets = {c["id"] for c in [*crews.json(),*drafts.json()] if not c.get("hidden")}
        print(f"Removing {len(targets)} current Crew and their member workers.", flush=True)
        for identifier in sorted(targets):
            response = client.delete("/crew/"+identifier)
            response.raise_for_status()
        remaining = client.get("/crew"); remaining.raise_for_status()
        pending = client.get("/crew-drafts"); pending.raise_for_status()
        assert not remaining.json() and not pending.json(), "Deletion was incomplete"
        print(f"Deleted {len(targets)} Crew. No remaining Crew/drafts. Accounts and routes preserved.")


if __name__ == "__main__":
    main()
