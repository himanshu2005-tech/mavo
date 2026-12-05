"""Opening a page is reading; pressing Apply is not. A placement agent that opened listings by
their titles was stopped as if it had changed something, and its review could not be redone."""

from types import SimpleNamespace

from mavo.tasks import only_looked

LIST = "https://placements.example.com/jobs?sort=applyBy"


def click(after, **pressed):
    return SimpleNamespace(
        operation="browser.click",
        result={"url": after, "pressed": {"tag": "a", "link": True, "submits": False, **pressed}},
    )


def test_opening_a_listing_by_its_title_is_reading():
    assert only_looked(click("https://placements.example.com/job?id=7", text="ZFunds"), LIST)


def test_a_page_turn_is_reading():
    turn = SimpleNamespace(operation="browser.click", result={"url": LIST + "&page=2"})
    assert only_looked(turn, LIST)


def test_a_tab_or_filter_on_the_same_list_is_reading_but_not_one_named_like_an_action():
    tab = click(LIST + "&jobView=eligible", link=False, tag="button", text="Eligible")
    assert only_looked(tab, LIST)
    apply = click(LIST + "&applied=1", link=False, tag="button", text="Apply")
    assert not only_looked(apply, LIST)


def test_apply_submit_buttons_and_other_sites_are_not():
    assert not only_looked(click("https://placements.example.com/x", text="Apply now"), LIST)
    assert not only_looked(click("https://placements.example.com/x", link=False), LIST)
    assert not only_looked(click("https://placements.example.com/x", submits=True), LIST)
    assert not only_looked(click("https://elsewhere.example.com/x", text="Read more"), LIST)
    assert not only_looked(click(LIST, text="Filter"), LIST)  # nothing moved: unknown effect
    unknown = SimpleNamespace(operation="browser.click", result={"url": LIST + "/7"})
    assert not only_looked(unknown, LIST)  # nothing says what was pressed


def test_a_click_says_what_it_pressed():
    from tests.test_browser_control import act
    from tests.test_multi_agent import with_page

    html = """<html><body><a id="job" href="/jobs/1">ZFunds - Hiring</a>
    <form><button id="apply" type="submit">Apply</button></form></body></html>"""

    async def work(desktop, page):
        opened = await act(desktop, "browser.click", selector="#job")
        assert opened["pressed"]["link"] and opened["pressed"]["text"] == "ZFunds - Hiring"
        await act(desktop, "browser.navigate", goal="back to the jobs")
        applied = await act(desktop, "browser.click", selector="#apply")
        assert applied["pressed"]["submits"] and not applied["pressed"]["link"]

    with_page(html, work)


def test_opening_a_listing_by_clicking_its_table_row_is_reading():
    """The portal opens each job from its row, not a link: three such clicks made a read-only
    scout count as having changed something, and its run stopped after review with the jobs found."""
    detail = "https://placements.example.com/jobs/details?jid=17069&cId=2330"
    row = click(detail, link=False, tag="tr", text="C-DOT\nC-DOT for BTech 2027 batch [ PAID INTERNSHIP")
    assert only_looked(row, LIST)
    assert not only_looked(click(detail, link=False, tag="tr", text="Apply here"), LIST)
    assert not only_looked(click(detail, link=False, tag="tr", submits=True), LIST)
    assert not only_looked(click("https://elsewhere.example.com/x", link=False, tag="tr"), LIST)
    assert not only_looked(click(LIST, link=False, tag="tr", text="C-DOT"), LIST)  # stayed put
