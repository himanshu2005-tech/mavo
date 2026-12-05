"""How a page is looked at (observe.py): the text view by default, and a plain note, measured
in the page with no model call, when what matters is drawn as pictures."""

from mavo.observe import NO_LOOK, advise
from tests.test_browser_control import act
from tests.test_multi_agent import with_page

JOBS = """<html><body><h1>Eligible jobs</h1>
<table><tr><th>Company</th><th>Role</th><th>Apply by</th></tr>
<tr><td>Acme</td><td>Intern</td><td>1 Dec 2026</td></tr>
<tr><td>Globex</td><td>Analyst</td><td>3 Dec 2026</td></tr></table>
<button>Next page</button><a href="/help">Help</a>
<button aria-label="Close"><svg width="16" height="16"><path d="M0 0L16 16"/></svg></button>
</body></html>"""

CHART = """<html><body><h1>Usage</h1><canvas id="c" width="1100" height="600"></canvas>
<script>const x = document.getElementById('c').getContext('2d');
x.fillRect(10, 10, 300, 400);</script></body></html>"""

ICONS = (
    "<html><body><h1>Inbox</h1><p>3 messages</p>"
    + "".join(
        f'<button style="width:24px;height:24px"><svg width="20" height="20"><circle cx="{n}" '
        'cy="10" r="8"/></svg></button>'
        for n in range(8)
    )
    + "</body></html>"
)


def test_an_ordinary_page_is_read_as_text_with_no_note():
    async def work(desktop, page):
        read = await act(desktop, "browser.read")
        assert "observe" not in read and not read["view"].startswith("NOT ALL IN TEXT")
        assert read["tables"] and "Acme" in read["view"]

    with_page(JOBS, work)


def test_a_page_drawn_on_a_canvas_says_the_text_view_cannot_show_it():
    async def work(desktop, page):
        read = await act(desktop, "browser.read")
        assert read["observe"]["text_view_enough"] is False
        assert "canvas" in read["observe"]["why"]
        assert read["observe"]["next"] == NO_LOOK, "no picture tool yet: say so, never guess"
        assert read["view"].startswith("NOT ALL IN TEXT: The text view cannot show")

    with_page(CHART, work)


def test_icon_only_buttons_are_noticed_but_one_named_icon_is_not():
    async def work(desktop, page):
        read = await act(desktop, "browser.read")
        assert "8 of its 8 buttons and links are icons with no name" in read["observe"]["why"]

    with_page(ICONS, work)


def test_finding_nothing_twice_on_one_page_says_the_text_may_not_show_it():
    async def work(desktop, page):
        first = await act(desktop, "browser.read", find="Download report")
        assert "observe" not in first, "one miss is just a miss"
        second = await act(desktop, "browser.read", find="Export")
        assert "not found on it 2 times in a row" in second["observe"]["why"]
        hit = await act(desktop, "browser.read", find="Acme")
        assert "observe" not in hit and desktop.find_misses["count"] == 0

    with_page(JOBS, work)


def test_the_rules_need_real_signs_before_they_speak():
    assert advise({}, "plenty of text " * 50) is None
    assert advise({"canvases": 1, "canvas_share": 0.05}, "text " * 50) is None, "a small widget"
    assert advise({"unnamed_controls": 4, "controls": 5}, "text " * 50) is None, "under five"
    assert advise({"unnamed_controls": 6, "controls": 60}, "text " * 50) is None, "a few in many"
    assert advise({"big_pictures": 1}, "Photo")["why"].endswith("only pictures.")
    with_look = advise({"charts": 2}, "Sales", can_look=True)
    assert "2 charts" in with_look["why"] and 'browser.read {"look"' in with_look["next"]


class Eyes:
    """A stand-in for sight.py: an agent whose model can (or cannot) see, and what it says."""

    def __init__(self, sees=True, says="The bar chart's tallest bar is March, 42.", fails=None):
        self.sees, self.says, self.fails, self.pictures = sees, says, fails, []

    async def can_see(self, owner):
        return self.sees

    async def look(self, owner, picture, question):
        self.pictures.append((owner, picture, question))
        if self.fails:
            raise self.fails
        return {"answer": self.says, "model": "vision/model"}


def test_an_agent_whose_model_sees_is_told_to_look_and_gets_the_answer_in_words():
    eyes = Eyes()

    async def work(desktop, page):
        desktop.sight = eyes
        read = await act(desktop, "browser.read")
        assert '"look"' in read["observe"]["next"], "it is told how to look, not to give up"
        looked = await act(desktop, "browser.read", look="Which month has the tallest bar?")
        assert looked["look"]["answer"].startswith("The bar chart's tallest bar is March")
        assert looked["view"].startswith("LOOKED AT A PICTURE OF THE PAGE (Which month")
        owner, picture, question = eyes.pictures[0]
        assert owner == "t" and picture[:2] == b"\xff\xd8", "one JPEG of the screen, sent once"
        assert question == "Which month has the tallest bar?"

    with_page(CHART, work)


def test_a_look_never_guesses_when_it_cannot_see_fails_or_has_looked_enough():
    async def work(desktop, page):
        blind = await act(desktop, "browser.read", look="What does the chart show?")
        assert blind["look"]["answer"] is None and "cannot see pictures" in blind["look"]["why"]
        desktop.sight = Eyes(sees=False)
        assert (await act(desktop, "browser.read", look="And now?"))["look"]["answer"] is None
        desktop.sight = Eyes(fails=ValueError("It reached its daily limit of 200 AI calls"))
        failed = await act(desktop, "browser.read", look="What does the chart show?")
        assert "daily limit" in failed["look"]["why"] and failed["view"].startswith("LOOKED AT")
        desktop.sight = eyes = Eyes()
        for _ in range(desktop.LOOKS - 1):
            assert (await act(desktop, "browser.read", look="What is it?"))["look"]["answer"]
        capped = await act(desktop, "browser.read", look="What is it?")
        assert capped["look"]["answer"] is None and "last half hour" in capped["look"]["why"]
        assert len(eyes.pictures) == desktop.LOOKS - 1, "the failed one counted; no extra call"

    with_page(CHART, work)


def test_look_is_its_own_read_not_mixed_with_find_or_a_table_query():
    import pytest
    from pydantic import ValidationError

    from mavo.desktop_actions import BrowserRead

    assert BrowserRead(look="What is on the chart?", scroll=True).look
    with pytest.raises(ValidationError):
        BrowserRead(look="What is on the chart?", find="Sales")
    assert BrowserRead.model_validate({"look": ""}).look is None, "blank means not asked"


def test_rows_of_a_long_list_fit_and_any_left_out_are_named():
    from mavo.found_pages import rows_from

    def page(n):
        rows = "\n".join(f"{i}. Company {n}-{i} | Intern | 30 Nov 2026 | Open" for i in range(20))
        return {"url": f"https://jobs.example.com/?page={n}", "view": f"TABLE 1: A | B\n{rows}"}

    pages = [page(n) for n in range(1, 8)]
    everything = rows_from(pages)
    assert everything.count("\n- ") == 140 and "do not fit" not in everything
    cut = rows_from(pages, 2000)
    assert "rows of these pages were read but do not fit here" in cut
    assert "page=7" in cut.split("do not fit here")[1], "the pages left out are named"


def test_a_page_that_keeps_coming_back_empty_rests_and_two_rest_the_site(monkeypatch):
    """Run 4: a scout reloaded four empty list pages fourteen times. Run 7: resting the whole
    site after one page came back empty twice stopped the scout at page 4 of 7, when opening
    that page again had fixed it before. A page rests after three empty reads in a row; its
    site rests only when two of its pages are resting."""
    import asyncio

    import pytest

    from mavo.desktop_actions import DesktopActions

    desk = DesktopActions.__new__(DesktopActions)
    desk.blanks, desk.doing, desk.page = {}, None, None
    empty = {"view": "PAGE x\nTEXT: ", "text": "", "elements": [], "tables": []}
    full = {**empty, "text": "Company A Open", "elements": [{"ref": "e1"}]}
    replies = []
    at = {"url": ""}

    async def fake(operation, args, rule, owner, scope_guard=None):
        if operation == "browser.open":
            at["url"] = args["url"]
            return {"url": args["url"]}
        return dict(replies.pop(0))

    monkeypatch.setattr(desk, "_browser", fake)
    monkeypatch.setattr(desk, "page_of", lambda op, args: args.get("url") or at["url"])
    page = "https://jobs.example.com/?page={}".format

    def open_and_read(n, reply):
        asyncio.run(desk.browser("browser.open", {"url": page(n)}, {}, "scout"))
        replies.append(reply)
        return asyncio.run(desk.browser("browser.read", {}, {}, "scout"))

    first = open_and_read(4, empty)
    assert first["blank_page"] and first["view"].startswith("EMPTY PAGE")
    assert "browser.open" in first["view"] and "next page" in first["view"]
    open_and_read(4, empty)  # opened again, still empty: it may still be opened once more
    open_and_read(4, empty)
    with pytest.raises(ValueError, match="This page .* came back empty 3 times"):
        asyncio.run(desk.browser("browser.open", {"url": page(4)}, {}, "scout"))
    # The other pages of the site still load, and another agent is not affected.
    assert not open_and_read(5, full).get("blank_page")
    assert asyncio.run(desk.browser("browser.open", {"url": page(4)}, {}, "another agent"))
    assert not desk.blanks, "a page with content clears the site's empty pages"

    for n in (4, 6):  # two pages empty three times each: the site rests
        for _ in range(3):
            open_and_read(n, empty)
    with pytest.raises(ValueError, match="not loading it for ten minutes"):
        asyncio.run(desk.browser("browser.open", {"url": page(7)}, {}, "scout"))
    for key in desk.blanks:
        desk.blanks[key] = (3, 0.0)  # ten minutes on
    assert not open_and_read(7, full).get("blank_page")
    assert not desk.blanks
