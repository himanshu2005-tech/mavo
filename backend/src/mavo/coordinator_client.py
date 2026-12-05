"""Mavo Core runs on the person's own model. There is no hosted coordinator and no account.

The model chosen for Mavo Core in setup (or Settings) plans and talks with the person; see
CrewPlanner.own_route. This stand-in only answers when no model is set up at all."""

from mavo.core_errors import problem

NO_CORE_MODEL = "Choose a model for Mavo Core in Settings."


class CoordinatorUnavailable(RuntimeError):
    def __init__(self, message=None, *, code=None, request_id=None):
        self.problem = problem(code, request_id) if code else None
        super().__init__(
            message
            or (
                self.problem["message"] + " " + self.problem["action"]
                if self.problem
                else "Mavo Core could not complete this request."
            )
        )


class LocalCore:
    """No hosted Core: with no model of the person's to plan with, say what to do."""

    available = False  # never plans itself; CrewPlanner uses the person's own model
    url = None

    def invalidate_status(self):
        return None

    async def status(self):
        return {
            "configured": False,
            "connected": False,
            "provider": "Mavo Core",
            "model": None,
            "error": NO_CORE_MODEL,
        }

    async def complete(self, turn):
        raise CoordinatorUnavailable(code="core_model_missing")
