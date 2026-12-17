"""Saved files: attached in the chat or added on the Knowledge page, read as text for the chat
and agents, and the only files an agent may attach to a web form (a résumé on a job site)."""

import base64
import io
import zipfile
from types import SimpleNamespace

import mavo.knowledge_files as knowledge_files
from mavo.crew_planner import with_attachments


def docx(text: str) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr(
            "word/document.xml",
            f"<w:document><w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>",
        )
    return data.getvalue()


def test_compressed_document_xml_has_an_expansion_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(knowledge_files, "MAX_DOCUMENT_XML", 100)
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", "x" * 10000)
    path = tmp_path / "large.docx"
    path.write_bytes(data.getvalue())
    assert knowledge_files.extract_text(path) == ""


def upload(client, auth, name, content):
    return client.post(
        "/api/v1/files",
        headers=auth,
        json={"name": name, "data": base64.b64encode(content).decode()},
    )


def test_a_file_is_saved_read_listed_downloaded_replaced_and_removed(client, auth, tmp_path):
    saved = upload(client, auth, "Resume.docx", docx("Asha Python React"))
    assert saved.status_code == 201
    item = saved.json()
    assert item["name"] == "Resume.docx" and item["words"] == 3
    assert [f["name"] for f in client.get("/api/v1/files", headers=auth).json()] == ["Resume.docx"]
    got = client.get(f"/api/v1/files/{item['id']}", headers=auth)
    assert got.status_code == 200 and got.content.startswith(b"PK")
    # The same name again is a newer version, not a second copy.
    newer = upload(client, auth, "resume.docx", docx("Updated")).json()
    files = client.get("/api/v1/files", headers=auth).json()
    assert [f["id"] for f in files] == [newer["id"]]
    assert client.delete(f"/api/v1/files/{newer['id']}", headers=auth).status_code == 204
    assert client.get("/api/v1/files", headers=auth).json() == []


def test_only_document_and_image_files_are_kept(client, auth):
    refused = upload(client, auth, "setup.exe", b"MZ")
    assert refused.status_code == 400 and "PDF" in refused.json()["detail"]
    named = upload(client, auth, "..\\..\\notes.txt", b"hello").json()
    assert named["name"] == "notes.txt"  # never a path out of Mavo's folder


def test_an_agent_finds_a_saved_file_by_name_and_nothing_else(tmp_path):
    knowledge_files.add(tmp_path, "Resume.pdf", b"%PDF-1.4 not really")
    assert knowledge_files.find(tmp_path, "resume")[0]["name"] == "Resume.pdf"
    assert knowledge_files.find(tmp_path, "RESUME.PDF") is not None
    assert knowledge_files.find(tmp_path, "C:/Windows/win.ini") is None
    assert "Resume.pdf" in knowledge_files.files_block(tmp_path)
    assert knowledge_files.files_block(None) == ""


def test_an_attached_file_is_read_by_the_model_within_a_chat_message(tmp_path, monkeypatch):
    item = knowledge_files.add(tmp_path, "Cover.txt", b"I built Mavo, a desktop assistant.")
    monkeypatch.setattr(knowledge_files, "ACTIVE", tmp_path)
    payload = SimpleNamespace(message="Tighten my cover letter", attachments=[item["id"]])
    text = with_attachments(payload, [item])
    assert text.startswith("Tighten my cover letter")
    assert "ATTACHED FILE Cover.txt" in text and "I built Mavo" in text
    long = SimpleNamespace(message="x" * 7990, attachments=[item["id"]])
    assert len(with_attachments(long, [item])) <= 8000


def test_a_saved_file_can_say_what_it_is_and_agents_see_it(tmp_path):
    """ "This is my résumé": a note on a file, kept across a newer version, shown to agents."""
    from mavo import knowledge_files

    item = knowledge_files.add(tmp_path, "CV_final_v3.pdf", b"%PDF-1.4 cv")
    knowledge_files.describe(tmp_path, item["id"], "  My résumé for   software roles ")
    assert knowledge_files.listing(tmp_path)[-1]["about"] == "My résumé for software roles"
    assert "CV_final_v3.pdf: My résumé for software roles" in knowledge_files.files_block(tmp_path)
    newer = knowledge_files.add(tmp_path, "CV_final_v3.pdf", b"%PDF-1.4 cv v4")
    assert newer["about"] == "My résumé for software roles"  # a newer version keeps its note
    knowledge_files.describe(tmp_path, newer["id"], "")
    assert "about" not in knowledge_files.listing(tmp_path)[-1]


def a_pdf() -> bytes:
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument.new()
    document.new_page(200, 300)
    data = io.BytesIO()
    document.save(data)
    return data.getvalue()


def test_each_file_card_shows_what_is_inside(client, auth):
    """A PDF shows its first page, an image itself, a table its rows, a Word file its words;
    a page is drawn once and goes when the file does."""
    pdf = upload(client, auth, "Resume.pdf", a_pdf()).json()
    page = client.get(f"/api/v1/files/{pdf['id']}/preview", headers=auth).json()
    assert page["kind"] == "image" and page["src"].startswith("data:image/png;base64,")
    png = base64.b64decode(page["src"].split(",", 1)[1])
    assert (
        png.startswith(b"\x89PNG")
        and int.from_bytes(png[16:20], "big") == knowledge_files.PREVIEW_WIDTH
    )
    again = client.get(f"/api/v1/files/{pdf['id']}/preview", headers=auth).json()
    assert again == page

    table = upload(client, auth, "marks.csv", b"subject,mark\nmaths,90\nphysics,85\n").json()
    shown = client.get(f"/api/v1/files/{table['id']}/preview", headers=auth).json()
    assert shown == {"kind": "text", "text": "subject,mark\nmaths,90\nphysics,85"}

    word = upload(client, auth, "letter.docx", docx("Dear team")).json()
    assert client.get(f"/api/v1/files/{word['id']}/preview", headers=auth).json() == {
        "kind": "text",
        "text": "Dear team",
    }

    broken = upload(client, auth, "broken.pdf", b"%PDF-not really").json()
    assert client.get(f"/api/v1/files/{broken['id']}/preview", headers=auth).json() == {
        "kind": "none"
    }

    assert client.delete(f"/api/v1/files/{pdf['id']}", headers=auth).status_code == 204
    assert client.get(f"/api/v1/files/{pdf['id']}/preview", headers=auth).status_code == 404


def test_every_agent_that_can_email_is_told_which_files_it_may_attach(tmp_path, monkeypatch):
    """An agent replying from the inbox ("send them my assignment") sees the saved files by
    name and what they are, and is told to put them in "attachments"; one that cannot email is
    not handed the list."""
    from mavo import desk

    monkeypatch.setattr(knowledge_files, "ACTIVE", tmp_path)
    item = knowledge_files.add(tmp_path, "Assignment-3.pdf", b"%PDF-1.4 fake")
    knowledge_files.describe(tmp_path, item["id"], "My DBMS assignment")
    tools = desk.tool_list(["gmail.send"], calendar=False)
    assert '"attachments"' in tools
    assert "Assignment-3.pdf (My DBMS assignment)" in tools
    assert "Assignment-3.pdf" not in desk.tool_list(["calendar.create"], calendar=False)
    shared = knowledge_files.files_block(tmp_path)
    assert '"attachments"' in shared and "Assignment-3.pdf: My DBMS assignment" in shared


def test_an_agent_finds_the_persons_documents_by_words_and_is_told_how_to_read_them(tmp_path):
    """The chat said twice it "can't read PDF marksheets" while Mavo held their text. An agent
    can look first: saved files by what the person said each is, their name or their text, and
    workplace files; every match says how to read it, and a miss lists what is saved."""
    from mavo.document_search import find_documents

    data = tmp_path / "data"
    sheet = knowledge_files.add(
        data, "edu-2024-III.txt", b"STATEMENT OF MARKS III Semester SGPA 7.96"
    )
    knowledge_files.describe(data, sheet["id"], "Mark sheet")
    knowledge_files.add(data, "paper.txt", b"Agentic Knowledge Graph RAG")
    work = tmp_path / "work"
    (work / "charts").mkdir(parents=True)
    (work / "charts" / "plot_marks.py").write_text("sgpa = [7.83, 7.74]", encoding="utf-8")

    found = find_documents("marksheets", data, work)  # one word for "Mark sheet"
    assert found.startswith('SAVED FILE "edu-2024-III.txt" (Mark sheet)')
    assert 'files.read {"path": "edu-2024-III.txt"}' in found
    assert "paper.txt" not in found
    assert "SGPA 7.96" in find_documents("sgpa", data, work)  # by its text
    assert "plot_marks.py" in find_documents("plot marks", data, work)
    assert "plot_marks.py" not in find_documents("plot marks", data, None)  # no workplace access
    missed = find_documents("resume", data, work)
    assert missed.startswith("Nothing in the saved files and the workplace matches 'resume'")
    assert '"paper.txt"' in missed and '"edu-2024-III.txt" (Mark sheet)' in missed
