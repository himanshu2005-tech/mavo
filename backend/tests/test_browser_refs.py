# ruff: noqa: E501
"""Refs that mean one thing, actions that say what they did, waits that say whether they worked.

Seen in real runs: a list's page 2 drawn into page 1's rows, so a ref from the first read
clicked a different job; a list a site redrew reported as "gone"; a wait that silently passed;
a click that did nothing, repeated four times; twenty identical "Apply" buttons."""

import pytest

from tests.test_browser_control import act
from tests.test_multi_agent import with_page

JOBS = """<html><body><h1>Jobs</h1>
<table><thead><tr><th>Company</th><th>Role</th></tr></thead><tbody id="rows">
<tr onclick="window.opened=this.cells[0].innerText"><td>ZFunds</td><td>Analyst</td></tr>
<tr onclick="window.opened=this.cells[0].innerText"><td>C-DOT</td><td>Intern</td></tr>
</tbody></table>
<ul><li><b>ZFunds</b> <button onclick="window.applied='ZFunds'">Apply</button></li>
<li><b>Kinaxis</b> <button onclick="window.applied='Kinaxis'">Apply</button></li></ul>
<button id="noop">Does nothing</button>
<button id="more" aria-expanded="false" onclick="this.setAttribute('aria-expanded','true');document.getElementById('menu').hidden=false">More</button>
<div id="menu" hidden><a href="/settings">Settings</a></div>
</body></html>"""


def row_ref(read, company):
    table = read["tables"][0]
    return next(r["ref"] for r in table["row_details"] if r["cells"][0]["text"] == company)


def element(read, name, near=None):
    return next(
        e for e in read["elements"] if e["name"] == name and (near is None or e.get("near") == near)
    )


def test_an_element_keeps_its_ref_across_reads_and_what_appeared_is_marked_new():
    async def work(desktop, page):
        first = await act(desktop, "browser.read")
        second = await act(desktop, "browser.read")
        assert element(first, "More")["ref"] == element(second, "More")["ref"]
        assert row_ref(first, "C-DOT") == row_ref(second, "C-DOT")
        await act(desktop, "browser.click", ref=element(second, "More")["ref"])
        third = await act(desktop, "browser.read")
        settings = element(third, "Settings")
        assert settings.get("new") is True and not element(third, "More").get("new")
        assert f'[{settings["ref"]}] link "Settings"' in third["view"] and "[new]" in third["view"]

    with_page(JOBS, work)


def test_a_row_a_page_reused_for_other_data_is_refused_not_clicked():
    """Page 2 of a list drawn into page 1's rows: the old ref must not open the new job."""

    async def work(desktop, page):
        read = await act(desktop, "browser.read")
        ref = row_ref(read, "ZFunds")
        await page.evaluate("document.querySelector('#rows tr td').textContent = 'EPAM'")
        with pytest.raises(ValueError, match="now shows something else.*Nothing was clicked"):
            await act(desktop, "browser.click", ref=ref)
        assert not await page.evaluate("!!window.opened")

    with_page(JOBS, work)


def test_a_list_the_site_redrew_is_found_again_and_the_right_row_is_opened():
    """The rows drawn again in another order (a framework re-render): same job, same click."""

    async def work(desktop, page):
        read = await act(desktop, "browser.read")
        ref = row_ref(read, "C-DOT")
        await page.evaluate(
            "const b=document.getElementById('rows');"
            "b.innerHTML=[...b.rows].reverse().map(r=>r.outerHTML.replace(/ data-mavo-ref=\"[^\"]*\"/g,'')).join('')"
        )
        result = await act(desktop, "browser.click", ref=ref)
        assert await page.evaluate("window.opened") == "C-DOT"
        assert result["effect"]["changed"] is False  # the click ran a script, nothing visible

    with_page(JOBS, work)


def test_a_ref_from_an_earlier_page_is_refused_even_if_the_same_thing_is_on_this_one():
    async def work(desktop, page):
        read = await act(desktop, "browser.read")
        ref = element(read, "More")["ref"]
        await page.goto("https://site.example.com/again")
        with pytest.raises(ValueError, match="earlier page"):
            await act(desktop, "browser.click", ref=ref)
        fresh = await act(desktop, "browser.read")
        numbers = lambda r: {int(e["ref"].lstrip("e")) for e in r["elements"]}  # noqa: E731
        assert min(numbers(fresh)) > max(numbers(read)), "a new page never reuses old numbers"

    with_page(JOBS, work)


def test_a_repeated_button_says_which_row_it_belongs_to():
    async def work(desktop, page):
        read = await act(desktop, "browser.read")
        apply = element(read, "Apply", near="Kinaxis")
        assert 'button "Apply" in "Kinaxis"' in read["view"]
        await act(desktop, "browser.click", ref=apply["ref"])
        assert await page.evaluate("window.applied") == "Kinaxis"
        assert "near" not in element(read, "More")

    with_page(JOBS, work)


def test_a_click_says_what_it_changed_and_when_it_changed_nothing():
    async def work(desktop, page):
        read = await act(desktop, "browser.read")
        nothing = await act(desktop, "browser.click", ref=element(read, "Does nothing")["ref"])
        assert nothing["effect"]["changed"] is False
        assert "do not repeat" in nothing["effect"]["summary"]
        opened = await act(desktop, "browser.click", ref=element(read, "More")["ref"])
        assert opened["effect"]["changed"] is True
        assert "menu or section opened" in opened["effect"]["summary"]

    with_page(JOBS, work)


def test_a_wait_waits_for_the_condition_and_says_whether_it_came_true():
    html = """<html><body><p id="s">Loading…</p><script>
    setTimeout(() => { document.getElementById('s').textContent = '3 matches'; history.pushState({}, '', '/results'); }, 600);
    </script></body></html>"""

    async def work(desktop, page):
        done = await act(
            desktop, "browser.wait", gone="Loading", text="3 MATCHES", url="/results", seconds=5
        )
        assert done["wait"]["met"] is True
        assert done["wait"]["conditions"] == {"text": True, "gone": True, "url": True}
        missing = await act(desktop, "browser.wait", text="No such words", seconds=1)
        assert missing["wait"]["met"] is False and "read the page" in missing["wait"]["note"]
        paused = await act(desktop, "browser.wait", seconds=0.5)
        assert paused["paused_seconds"] == 0.5

    with_page(html, work)


def test_a_long_page_keeps_the_dialog_and_what_is_on_screen_not_whatever_came_first():
    from mavo.desktop_actions import DesktopActions

    elements = [{"ref": f"e{i}", "role": "link", "name": f"Footer {i}"} for i in range(300)]
    elements[150] = {"ref": "e150", "role": "button", "name": "Next page", "inview": 1}
    elements[299] = {"ref": "e299", "role": "button", "name": "Close", "new": True}
    elements[200] = {"ref": "e200", "role": "textbox", "name": "Search"}
    snapshot = {"elements": elements, "dialogs": [{"controls": [{"ref": "e10"}]}]}
    kept = [e["ref"] for e in DesktopActions.shortlist(snapshot)]
    assert len(kept) == 220
    assert {"e10", "e150", "e200", "e299"} <= set(kept)
    assert kept == sorted(kept, key=lambda r: int(r[1:])), "page order is kept"


def test_an_unchanged_element_with_a_new_generated_id_is_the_same_element():
    from mavo.desktop_actions import DesktopActions

    was = '["BUTTON",":r4:","","","","Apply",""]'
    assert DesktopActions.same_thing(was, '["BUTTON",":r9:","","","","Apply",""]')
    assert not DesktopActions.same_thing(was, '["BUTTON",":r4:","","","","Withdraw",""]')


def test_a_form_field_keeps_one_ref_and_radios_of_one_group_are_told_apart():
    """A field is listed both as a control and inside its form: one ref for both. Radios of one
    group differ only by value, and a redrawn group still finds the very radio that was read."""
    html = """<html><body><form id="f"><label for="b">Branch</label><select id="b"><option>CSE</option></select>
    <fieldset><label><input type="radio" name="g" value="male"> Male</label>
    <label><input type="radio" name="g" value="female"> Female</label></fieldset></form></body></html>"""

    async def work(desktop, page):
        read = await act(desktop, "browser.read")
        female = element(read, "Female")["ref"]
        assert female in {f["ref"] for f in read["forms"][0]["fields"]}
        await page.evaluate(
            "const fs=document.querySelector('fieldset');"
            'fs.innerHTML=fs.innerHTML.replace(/ data-mavo-ref="[^"]*"/g,\'\')'
        )
        await act(desktop, "browser.click", ref=female)
        assert await page.evaluate("document.querySelector('[value=female]').checked")

    with_page(html, work)


def test_an_empty_optional_value_is_not_given_but_an_empty_required_one_is_refused():
    """A scout's page reads carried "find": "" and the whole run failed as an invalid reply."""
    import pytest
    from pydantic import ValidationError

    from mavo.desktop_actions import BrowserNavigate, BrowserRead

    assert BrowserRead.model_validate({"find": "", "ref": " ", "scroll": True}).find is None
    with pytest.raises(ValidationError):
        BrowserNavigate.model_validate({"goal": ""})
