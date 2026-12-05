"""The Presenter writes what the person reads: neat, and only from what the agents found."""

import asyncio
from types import SimpleNamespace

from mavo.presenter import faithful, needs_presenting, present

ROUTE = SimpleNamespace(provider="ollama", model="m", credential_id=None)
ROWS = "ROWS READ (exactly as Mavo's browser read them).\n\nhttps://portal.example.com/jobs\n" + (
    "\n".join(
        f"- Company {n} Intern | 20K Per Month | 30 Nov 2026 | Open For Applications"
        for n in range(8)
    )
)
GOOD = r"""\textbf{8 open roles} close on 30 Nov 2026.

\section{Open now}
\begin{tabular}{lll}
Company & Pay & Apply by \\
Company 0 & 20K per month & 30 Nov 2026 \\
\end{tabular}
\href{https://portal.example.com/jobs}{Open the portal}"""


def run(reply):
    async def chat(provider, model, messages, system=None, credential_id=None):
        assert "PRESENTER" in system and "Company 3 Intern" in messages[-1]["content"]
        if isinstance(reply, Exception):
            raise reply
        return reply

    return asyncio.run(present(chat, ROUTE, "Find open placements", ROWS))


def test_a_raw_result_is_written_up_neatly():
    assert run(GOOD) == GOOD


def test_a_short_line_costs_no_call():
    async def chat(*a, **k):
        raise AssertionError("no call for a short line")

    assert asyncio.run(present(chat, ROUTE, "job", "Nothing new.")) == "Nothing new."
    assert not needs_presenting(r"Credits left: \textbf{\$0.50}")


def test_an_invented_link_or_figure_or_a_failure_keeps_the_agents_own_words():
    assert run(GOOD.replace("portal.example.com/jobs", "evil.example.com")) == ROWS
    assert run(GOOD.replace("20K", "90K")) == ROWS
    assert run(RuntimeError("provider down")) == ROWS
    assert run("") == ROWS


def test_every_action_outcome_is_kept():
    given = "Long report. " * 40 + "\nDone: Create event\nNot done: Send & reply: refused"
    assert not faithful(given, r"\textbf{Done.} The event was created and the reply was sent.")
    assert faithful(
        given,
        r"\section{What happened}\begin{itemize}\item Done: Create event "
        r"\item Not done: Send \& reply (refused)\end{itemize}",
    )
