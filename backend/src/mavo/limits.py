"""The only AI-call limits Mavo enforces: large ceilings that stop a runaway, never ordinary work.

A crew used to carry several small budgets (calls per run, calls per agent, a cycle budget, a
setup ceiling, "spare" calls), each set by a model when the crew was designed. An agent cannot
know in advance how many steps a job takes, so those numbers cut good work short ("It needed one
more step to finish", "2 measured + 3 spare = 5 calls; ceiling 3"). Now the per-crew numbers are
kept only as stored history; what counts is here.
"""

RUN_MAX = 40  # AI calls one run may make with nothing to show; progress moves it on (below)
STALL_ROOM = 14  # calls an agent may go without any new result before it must stop (at least)
STALL_MAX = 40  # however long its plan, never more than this without anything new
RUN_HARD = 240  # however well it goes: one run never makes more than this (a runaway bill)
CYCLE_MAX = 600  # one task or crew cycle, all its agents together
DAY_MAX = 500  # one crew in one day: a mail storm or a loop cannot run up a bill


def run_room(observation, steps=None) -> int:
    """How many AI calls this run may make. Work, not a count, decides: each step that got
    something done (a page opened, a row read, a change made) moves the ceiling on, so an agent
    that is getting somewhere keeps going. A job-portal agent working through listing after
    listing was stopped by a fixed count. Only a long stretch with nothing new ends it."""
    observation = observation or {}
    steps = max(int(observation.get("automation_steps", 0) or 0), int(steps or 0))
    progress = min(int(observation.get("progress_at", 0) or 0), steps)
    return min(RUN_HARD, max(RUN_MAX, progress + stall_room(observation)))


def stall_room(observation) -> int:
    """Calls an agent may make without anything new, estimated from its own plan: about three a
    planned step still to do (a look, a read, a write-up), never under STALL_ROOM and never over
    STALL_MAX. A placement scout with a long plan was stopped mid-way by the fixed 14; a short
    job still stops as soon as it stalls."""
    left = int((observation or {}).get("plan_left", 0) or 0)
    return max(STALL_ROOM, min(STALL_MAX, 3 * left + 4))


def day_limit(crew) -> int:
    """A crew's daily ceiling: DAY_MAX, or more if the person's schedule asked for more."""
    return max(int(getattr(crew, "daily_call_limit", 0) or 0), DAY_MAX)
