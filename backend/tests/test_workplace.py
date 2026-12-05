"""Mavo's workplace: the one folder where it works on this computer. Chosen in setup, it is where
new projects go and the only place a one-time agent may read, write and run commands."""

from mavo.database import WorkspaceSetting


def test_choosing_a_workplace_lets_one_time_agents_work_there_and_only_there(
    client, auth, tmp_path
):
    runtime = client.app.state.crew_runtime
    rules = runtime.actions.rules
    first = client.get("/api/v1/workplace", headers=auth).json()
    assert first["folder"] is None and first["suggested"].endswith("Mavo")
    # Defaults the person set themselves: one allowed anywhere, one limited to their folder.
    with runtime.factory() as session:
        session.add(
            WorkspaceSetting(
                key=rules.key("files.read", None),
                value={"enabled": True, "mode": "unrestricted", "folders": [], "revision": "r1"},
            )
        )
        session.add(
            WorkspaceSetting(
                key=rules.key("files.list", None),
                value={
                    "enabled": True,
                    "mode": "restricted",
                    "folders": ["D:\Mine"],
                    "revision": "r2",
                },
            )
        )
        session.commit()
    place = tmp_path / "Mavo"
    chosen = client.put("/api/v1/workplace", headers=auth, json={"folder": str(place)}).json()
    assert chosen["folder"] == str(place) and place.is_dir()
    assert runtime.actions.desktop.projects.default_root == place  # new projects go there
    with runtime.factory() as session:
        write = rules.read(session, "files.write")
        run = rules.read(session, "terminal.run")
        assert write["enabled"] and write["mode"] == "restricted"
        assert write["folders"] == [str(place)]
        assert run["enabled"] and run["folders"] == [str(place)]
        assert rules.read(session, "files.read")["mode"] == "unrestricted"  # theirs, untouched
        assert rules.read(session, "files.list")["folders"] == ["D:\Mine", str(place)]
    # Moved: the new folder replaces the old one wherever Mavo put it.
    moved = tmp_path / "Work"
    client.put("/api/v1/workplace", headers=auth, json={"folder": str(moved)})
    with runtime.factory() as session:
        assert rules.read(session, "files.write")["folders"] == [str(moved)]
        assert rules.read(session, "files.list")["folders"] == ["D:\Mine", str(moved)]


def test_a_whole_drive_or_windows_folders_are_not_a_workplace(client, auth, monkeypatch):
    monkeypatch.setenv("SystemRoot", "C:\Windows")
    for folder, said in (
        ("C:\\", "not a whole drive"),
        ("C:\Windows\Temp", "not one of"),
        ("relative\path", "full folder path"),
    ):
        refused = client.put("/api/v1/workplace", headers=auth, json={"folder": folder})
        assert refused.status_code == 400 and said in refused.json()["detail"], folder


def test_a_file_or_a_whole_folder_in_the_workplace_can_be_emailed_and_nothing_outside(tmp_path):
    """ "Zip and send the project folder": a workplace folder goes as one .zip, a file as itself;
    a path outside the workplace, a .. or a link out of it never does."""
    import io
    import zipfile
    from email.message import EmailMessage

    import pytest

    from mavo.action_inputs import SendMail
    from mavo.google_actions import ActionRejected, attach_saved_files

    place = tmp_path / "Mavo"
    (place / "Pomodoro" / "src").mkdir(parents=True)
    (place / "Pomodoro" / "index.html").write_text("<h1>Timer</h1>", encoding="utf-8")
    (place / "Pomodoro" / "src" / "app.js").write_text("start()", encoding="utf-8")
    (place / "notes.txt").write_text("hello", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("not yours", encoding="utf-8")
    message = EmailMessage()
    message.set_content("Here it is.")
    attach_saved_files(message, ["Pomodoro", "notes.txt"], place)
    parts = {p.get_filename(): p.get_payload(decode=True) for p in message.iter_attachments()}
    assert set(parts) == {"Pomodoro.zip", "notes.txt"}
    names = zipfile.ZipFile(io.BytesIO(parts["Pomodoro.zip"])).namelist()
    assert sorted(names) == ["index.html", "src/app.js"]
    for outside in (str(tmp_path / "secret.txt"), "../secret.txt"):
        with pytest.raises(ActionRejected, match="not one of your saved files"):
            attach_saved_files(EmailMessage(), [outside.replace("../", "x/../../")], place)
    with pytest.raises(ValueError, match="inside your workplace"):
        SendMail.model_validate(
            {"to": "a@example.com", "subject": "s", "body": "b", "attachments": ["../secret.txt"]}
        )


def test_an_agents_file_actions_and_commands_work_in_the_workplace(client, auth, tmp_path):
    from mavo.action_rules import Rule
    from mavo.workplace import confine, listing

    runtime = client.app.state.crew_runtime
    place = tmp_path / "Mavo"
    client.put("/api/v1/workplace", headers=auth, json={"folder": str(place)})
    (place / "Reports").mkdir()
    (place / "Reports" / "q3.pdf").write_bytes(b"%PDF")
    with runtime.factory() as session:
        anywhere = confine(session, "files.write", Rule(enabled=True, mode="unrestricted"))
        assert anywhere.mode == "restricted" and anywhere.folders == [str(place)]
        theirs = confine(
            session, "terminal.run", Rule(enabled=True, mode="restricted", folders=["D:\Mine"])
        )
        assert theirs.folders == ["D:\Mine"]  # the person's own limit is kept
        mail = confine(session, "gmail.send", Rule(enabled=True, mode="unrestricted"))
        assert mail.mode == "unrestricted"  # not a file action: unchanged
    assert listing(place) == ["Reports/", "Reports/q3.pdf"]
