# ruff: noqa: E501 -- browser-side JavaScript literals
"""Bounded projections of authorized browser reads, never another browser executor."""

import hashlib
import json
from copy import deepcopy

HTML_FRAGMENT = r"""root => {
  let nodes=0, chars=0, truncated=false;
  const drop=new Set(['SCRIPT','STYLE','NOSCRIPT','TEMPLATE','IFRAME','OBJECT','EMBED','SVG','CANVAS']);
  const tags=new Set(['DIV','SPAN','P','SECTION','ARTICLE','MAIN','ASIDE','HEADER','FOOTER','NAV','FORM','LABEL','INPUT','TEXTAREA','SELECT','OPTION','OPTGROUP','BUTTON','TABLE','THEAD','TBODY','TFOOT','TR','TH','TD','CAPTION','COLGROUP','COL','UL','OL','LI','DL','DT','DD','A','STRONG','EM','SMALL','BR','H1','H2','H3','H4','H5','H6','FIELDSET','LEGEND','DETAILS','SUMMARY']);
  const attrs=new Set(['role','aria-label','aria-labelledby','aria-invalid','colspan','rowspan','type','name','id','data-mavo-ref','required','placeholder','title']);
  function copy(node) {
    if (++nodes>3000 || chars>=12000) { truncated=true; return null; }
    if (node.nodeType===3) { const text=node.textContent.slice(0,12000-chars); chars+=text.length; return document.createTextNode(text); }
    if (node.nodeType!==1 || drop.has(node.tagName)) return null;
    const style=getComputedStyle(node);
    if (node.hidden || node.getAttribute('aria-hidden')==='true' || style.display==='none' || style.visibility==='hidden' || (node.tagName==='INPUT' && ['hidden','password'].includes(node.type))) return null;
    // Never instantiate page-defined custom elements while performing a read.
    const out=document.createElement(tags.has(node.tagName)?node.tagName.toLowerCase():'div');
    for (const a of node.attributes) if (attrs.has(a.name)) out.setAttribute(a.name,a.value.slice(0,300));
    if (node.tagName==='A') { try { const u=new URL(node.getAttribute('href'),document.baseURI);
      if (['http:','https:'].includes(u.protocol)) {u.username='';u.password='';out.setAttribute('href',u.href.slice(0,2000));} } catch {} }
    if(node.tagName!=='TEXTAREA') for (const child of node.childNodes) {const c=copy(child);if(c)out.appendChild(c);if(truncated)break;}
    if (node.shadowRoot) for (const child of node.shadowRoot.childNodes) { const c=copy(child);if(c)out.appendChild(c);if(truncated)break; }
    return out;
  }
  const clean=copy(root), html=clean?clean.outerHTML:'';
  return {html:html.slice(0,16000),source_url:root.ownerDocument.URL,
    scope:'selected DOM fragment only',truncated:truncated||html.length>16000,
    omitted:'Scripts, hidden content, passwords, input values, handlers and embedded documents excluded.'};
}"""


def project_tables(snapshot, args, url=""):
    """The model selects columns/values; code applies a bounded, reproducible query.

    Never interprets domain meanings such as 'open job' and never declares full-site
    coverage from one DOM. Ambiguous columns and merged-cell filtering fail explicitly.
    """
    result = deepcopy(snapshot)
    tables = result.get("tables", [])
    target = args.get("table_ref")
    if target:
        tables = [t for t in tables if t.get("ref") == target]
        if not tables:
            raise ValueError("That table ref is unavailable. Read the page again for current refs.")
    remaining = 50000  # combined table output; never send unbounded congested-page HTML
    for table in tables:
        rows = table.get("row_details") or [
            {"index": i, "cells": [{"text": text} for text in row]}
            for i, row in enumerate(table["rows"])
        ]
        filters = args.get("filters") or []
        if filters and table.get("nested_tables"):
            raise ValueError(
                "This is a layout table containing other tables. Query the child table's own ref, not its layout container."
            )
        if filters and table.get("complex_headers"):
            raise ValueError(
                "Merged cells or multi-level headers need inspection before filtering. Request this table's targeted HTML; do not guess column alignment."
            )
        if (
            filters
            and table["headers"]
            and any(len(r["cells"]) != len(table["headers"]) for r in rows)
        ):
            raise ValueError(
                "Header and row column counts differ. Inspect the table's HTML before filtering."
            )
        for condition in filters:
            column = condition["column"]
            if isinstance(column, str):
                headers = [
                    i
                    for i, h in enumerate(table["headers"])
                    if h.casefold().strip() == column.casefold().strip()
                ]
                if len(headers) != 1:
                    raise ValueError(
                        "Column header is missing or ambiguous. Use a verified zero-based column index."
                    )
                column = headers[0]
            if any(column >= len(r["cells"]) for r in rows):
                raise ValueError(
                    "This table has inconsistent column counts; inspect its HTML before filtering."
                )
            value = condition["value"].casefold().strip()
            rows = [
                r
                for r in rows
                if (
                    r["cells"][column]["text"].casefold().strip() == value
                    if condition.get("operator", "equals") == "equals"
                    else value in r["cells"][column]["text"].casefold()
                )
            ]
        count = len(rows)
        offset, limit = args.get("row_offset", 0), args.get("row_limit", 60)
        candidates = rows[offset : offset + limit]
        rows = []
        for row in candidates:
            serialized = json.dumps(row, ensure_ascii=False)
            if len(serialized) > remaining:
                break
            remaining -= len(serialized)
            row["source_url"] = url
            semantic = [
                {
                    **{k: v for k, v in c.items() if k != "links"},
                    "links": [
                        {k: v for k, v in link.items() if k != "ref"} for link in c.get("links", [])
                    ],
                }
                for c in row["cells"]
            ]
            row["fingerprint"] = hashlib.sha256(
                json.dumps(semantic, sort_keys=True, ensure_ascii=False).encode()
            ).hexdigest()
            rows.append(row)
        table.update(
            row_details=rows,
            rows=[[c["text"] for c in r["cells"]] for r in rows],
            row_offset=offset,
            matched_rows=count,
            coverage={
                "scope": "current rendered DOM only",
                "dom_rows": table["total_rows"],
                "matched_rows": count,
                "returned_rows": len(rows),
                "more_matching_rows": offset + len(rows) < count,
                "extraction_truncated": table.get("extraction_truncated", False),
                "output_budget_truncated": len(rows) < len(candidates),
                "declared_rowcount": table.get("declared_rowcount"),
                "other_pages_checked": False,
            },
        )
    result["tables"] = tables
    for form in result.get("forms", []):
        candidates = form.get("fields", [])
        fields = []
        for field in candidates:
            size = len(json.dumps(field, ensure_ascii=False))
            if size > remaining:
                break
            remaining -= size
            fields.append(field)
        form.update(
            fields=fields,
            fields_returned=len(fields),
            fields_truncated=len(fields) < len(candidates),
        )
    return result


def evidence_hash(url, tables, text):
    # Refs change on each read; do not mistake refreshed refs for changed content.
    content = {
        "url": url,
        "tables": [
            {
                "headers": t["headers"],
                "rows": t["rows"],
                "links": [
                    [
                        [
                            {"text": link.get("text"), "url": link.get("url")}
                            for link in c.get("links", [])
                        ]
                        for c in row["cells"]
                    ]
                    for row in t.get("row_details", [])
                ],
            }
            for t in tables
        ],
        "text": text,
    }
    return hashlib.sha256(
        json.dumps(content, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
