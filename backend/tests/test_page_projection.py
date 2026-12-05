"""Generic dense-page reads with real Chromium and deterministic filters; no live websites."""

from copy import deepcopy

import pytest
from pydantic import ValidationError

from mavo.desktop_actions import BrowserRead
from mavo.page_projection import evidence_hash, project_tables
from tests.test_multi_agent import SITE_RULE, with_page


def table():
    return {
        "elements": [],
        "tables": [
            {
                "ref": "e1",
                "headers": ["Role", "State"],
                "rows": [["A", "Available"], ["B", "Unavailable"], ["C", "Available"]],
                "total_rows": 3,
            }
        ],
    }


def test_model_selected_filter_is_exact_and_coverage_never_claims_whole_site():
    original = table()
    args = BrowserRead(
        table_ref="e1", filters=[{"column": "State", "value": "Available"}], row_limit=1
    ).model_dump()
    first = project_tables(original, args, url="https://example.com/list")
    result = first["tables"][0]
    assert result["rows"] == [["A", "Available"]]
    assert result["coverage"]["matched_rows"] == 2
    assert result["coverage"]["more_matching_rows"]
    assert not result["coverage"]["other_pages_checked"]
    second = project_tables(original, {**args, "row_offset": 1})
    assert second["tables"][0]["rows"] == [["C", "Available"]]
    assert len(original["tables"][0]["rows"]) == 3  # projection never mutates evidence


@pytest.mark.parametrize(
    "problem", ["duplicate_header", "merged_cells", "missing_column", "missing_table"]
)
def test_uncertain_table_queries_fail_without_guessing(problem):
    data, args = (
        table(),
        {"table_ref": "e1", "filters": [{"column": "State", "value": "Available"}]},
    )
    if problem == "duplicate_header":
        data["tables"][0]["headers"] = ["State", "State"]
    elif problem == "merged_cells":
        data["tables"][0]["complex_headers"] = True
    elif problem == "missing_column":
        args["filters"][0]["column"] = "Nonexistent"
    else:
        args["table_ref"] = "e2"
    with pytest.raises(ValueError):
        project_tables(data, args)


def test_invalid_fragment_and_query_arguments_are_rejected():
    for args in (
        {"format": "html"},
        {"ref": "e1"},
        {"format": "html", "ref": "e1", "find": "x"},
        {"row_limit": 10000},
        {"filters": [{"column": -1, "value": "x"}]},
        {"ref": 'e1" onclick=evil'},
    ):
        with pytest.raises(ValidationError):
            BrowserRead(**args)


def test_inconsistent_row_columns_are_not_silently_misclassified():
    data = table()
    data["tables"][0]["rows"][0].append("Unexpected column")
    with pytest.raises(ValueError, match="column counts differ"):
        project_tables(
            data, {"table_ref": "e1", "filters": [{"column": "State", "value": "Available"}]}
        )


def test_row_fingerprints_ignore_ref_refresh_and_site_page_url():
    data = table()
    row = {
        "index": 0,
        "ref": "e4",
        "cells": [{"text": "A", "links": [{"ref": "e5", "url": "https://example.com/a"}]}],
    }
    data["tables"][0]["row_details"] = [row]
    a = project_tables(data, {}, url="https://example.com/page/1")["tables"][0]["row_details"][0]
    row["ref"] = "e6"
    row["cells"][0]["links"][0]["ref"] = "e7"
    b = project_tables(data, {}, url="https://example.com/page/2")["tables"][0]["row_details"][0]
    assert a["fingerprint"] == b["fingerprint"]
    assert a["source_url"] != b["source_url"]
    before = evidence_hash("u", data["tables"], "same text")
    row["cells"][0]["links"][0]["url"] = "https://example.com/different"
    assert evidence_hash("u", data["tables"], "same text") != before
    assert evidence_hash("u", table()["tables"], "data") == evidence_hash(
        "u", deepcopy(table()["tables"]), "data"
    )


DENSE = """<html><body><h1>Service portal</h1><nav aria-label="Pages"><button>Next</button></nav>
<table id="layout"><tr><td><form id="f"><label for="application">Application number</label>
<input id="application" required><input type="password" value="SECRET_PASSWORD">
<input type="hidden" value="SECRET_TOKEN"><button onclick="window.changed=true">Submit</button>
<span hidden>HIDDEN_SECRET</span><script>SECRET_SCRIPT</script></form>
<table id="records"><thead><tr><th>Record</th><th>State</th></tr></thead><tbody>
<tr><td><a href="/details?id=1">First record</a></td><td>Available</td></tr>
<tr><td>Second record</td><td>Unavailable</td></tr></tbody></table></td></tr></table>
<table><tr><td>Headerless first row</td><td>Keep me</td></tr>
<tr><td>Second</td><td>Also keep</td></tr></table>
<div role="grid" aria-rowcount="1000"><div role="row"><div role="columnheader">Name</div></div>
<div role="row"><div role="gridcell">Rendered record</div></div></div></body></html>"""


def test_nested_congested_page_preserves_records_forms_links_and_safe_html():
    async def work(desktop, page):
        result = await desktop.browser("browser.read", {}, SITE_RULE, "t")
        records = next(t for t in result["tables"] if t["headers"] == ["Record", "State"])
        assert len(records["rows"]) == 2
        assert records["row_details"][0]["cells"][0]["links"][0]["url"].endswith("/details?id=1")
        filtered = await desktop.browser(
            "browser.read",
            {
                "table_ref": records["ref"],
                "filters": [{"column": "State", "value": "Available"}],
            },
            SITE_RULE,
            "t",
        )
        assert filtered["tables"][0]["rows"] == [["First record", "Available"]]
        assert any(
            t["rows"][0][0] == "Headerless first row" for t in result["tables"] if not t["headers"]
        )
        grid = next(t for t in result["tables"] if t.get("declared_rowcount") == "1000")
        assert grid["coverage"]["dom_rows"] == 1
        assert not result["coverage"]["all_pages_checked"]
        fragment = await desktop.browser(
            "browser.read", {"format": "html", "ref": result["forms"][0]["ref"]}, SITE_RULE, "t"
        )
        assert "<form" in fragment["html"] and "Application number" in fragment["html"]
        for secret in (
            "SECRET_PASSWORD",
            "SECRET_TOKEN",
            "HIDDEN_SECRET",
            "SECRET_SCRIPT",
            "onclick=",
        ):
            assert secret not in fragment["html"]
        assert fragment["untrusted"] and not await page.evaluate("!!window.changed")

    with_page(DENSE, work)


def test_long_table_supports_offsets_without_claiming_all_rows_were_returned():
    html = (
        "<table><tr><th>Number</th></tr>"
        + "".join(f"<tr><td>{i}</td></tr>" for i in range(150))
        + "</table>"
    )

    async def work(desktop, page):
        first = await desktop.browser("browser.read", {}, SITE_RULE, "t")
        assert len(first["tables"][0]["rows"]) == 60
        more = await desktop.browser(
            "browser.read",
            {"table_ref": first["tables"][0]["ref"], "row_offset": 60, "row_limit": 100},
            SITE_RULE,
            "t",
        )
        assert more["tables"][0]["rows"][0] == ["60"]
        assert len(more["tables"][0]["rows"]) == 90
        assert first["content_hash"] == more["content_hash"]

    with_page(html, work)


def test_framed_table_queries_keep_frame_provenance_and_html_targets():
    html = """<html><body><h1>Portal</h1><iframe title="Records" srcdoc='
    <table><tr><th>Record</th><th>State</th></tr>
    <tr><td>Inside frame</td><td>Available</td></tr></table>'></iframe></body></html>"""

    async def work(desktop, page):
        result = await desktop.browser("browser.read", {}, SITE_RULE, "t")
        table = result["tables"][0]
        assert table["ref"].startswith("f1_") and table["frame_url"] == "about:srcdoc"
        filtered = await desktop.browser(
            "browser.read",
            {"table_ref": table["ref"], "filters": [{"column": "State", "value": "Available"}]},
            SITE_RULE,
            "t",
        )
        assert filtered["tables"][0]["rows"] == [["Inside frame", "Available"]]
        fragment = await desktop.browser(
            "browser.read", {"format": "html", "ref": table["ref"]}, SITE_RULE, "t"
        )
        assert "Inside frame" in fragment["html"]

    with_page(html, work)


def test_clickable_record_row_can_be_opened_by_its_observed_ref():
    html = """<html><body><table><tr><th>Record</th><th>State</th></tr>
    <tr onclick="document.getElementById('detail').textContent='Verified record details'">
    <td>Record A</td><td>Available</td></tr></table><p id="detail"></p></body></html>"""

    async def work(desktop, page):
        result = await desktop.browser("browser.read", {}, SITE_RULE, "t")
        ref = result["tables"][0]["row_details"][0]["ref"]
        assert ref
        await desktop.browser("browser.click", {"ref": ref}, SITE_RULE, "t")
        result = await desktop.browser("browser.read", {}, SITE_RULE, "t")
        assert "Verified record details" in result["text"]

    with_page(html, work)


def test_multilevel_headers_shadow_content_and_dynamic_rows_have_honest_evidence():
    html = """<html><head><meta charset="utf-8"></head><body><table id="records"><thead>
    <tr><th colspan="2">सेवाएँ</th></tr><tr><th>नाम</th><th>स्थिति</th></tr></thead>
    <tbody id="rows"><tr><td>प्रमाणपत्र</td><td>उपलब्ध</td></tr></tbody></table>
    <div id="host"></div><script>
    document.getElementById('host').attachShadow({mode:'open'}).innerHTML=
    '<label>Reference<input required></label>';
    </script></body></html>"""

    async def work(desktop, page):
        first = await desktop.browser("browser.read", {}, SITE_RULE, "t")
        records = first["tables"][0]
        assert records["headers"] == ["नाम", "स्थिति"]
        assert records["complex_headers"]
        with pytest.raises(ValueError, match="Merged cells"):
            await desktop.browser(
                "browser.read",
                {"table_ref": records["ref"], "filters": [{"column": "स्थिति", "value": "उपलब्ध"}]},
                SITE_RULE,
                "t",
            )
        fragment = await desktop.browser(
            "browser.read", {"format": "html", "ref": records["ref"]}, SITE_RULE, "t"
        )
        assert 'colspan="2"' in fragment["html"]
        assert any(e["name"] == "Reference" for e in first["elements"])
        await page.evaluate(
            "document.getElementById('rows').insertAdjacentHTML('beforeend',"
            "'<tr><td>New record</td><td>Available</td></tr>')"
        )
        second = await desktop.browser("browser.read", {}, SITE_RULE, "t")
        assert len(second["tables"][0]["rows"]) == 2
        assert first["content_hash"] != second["content_hash"]

    with_page(html, work)


def test_output_budget_is_explicit_and_sanitizer_never_constructs_page_custom_elements():
    data = table()
    data["tables"][0]["rows"] = [["x" * 600] * 40 for _ in range(100)]
    data["tables"][0]["total_rows"] = 100
    result = project_tables(data, {"row_limit": 100})["tables"][0]
    assert result["coverage"]["output_budget_truncated"]
    assert result["coverage"]["more_matching_rows"]

    html = """<html><body><form id="f"><div id="custom"></div></form><script>
    window.constructed=0;customElements.define('portal-widget',class extends HTMLElement {
      constructor(){super();window.constructed++;}
    });document.getElementById('custom').appendChild(document.createElement('portal-widget'));
    </script></body></html>"""

    async def work(desktop, page):
        # Give the otherwise empty form a visible box.
        await page.evaluate("document.getElementById('f').style.cssText='width:100px;height:100px'")
        first = await desktop.browser("browser.read", {}, SITE_RULE, "t")
        count = await page.evaluate("window.constructed")
        await desktop.browser(
            "browser.read", {"format": "html", "ref": first["forms"][0]["ref"]}, SITE_RULE, "t"
        )
        assert await page.evaluate("window.constructed") == count

    with_page(html, work)
