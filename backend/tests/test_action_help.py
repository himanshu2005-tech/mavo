"""Every action says what it is in one plain sentence, and every group what it is for: "Notes",
"Files" and "Projects" were told apart only by guessing."""

from mavo.action_help import GROUPS, describe, group_help
from mavo.action_registry import ACTION_SPECS


def test_every_action_and_group_is_explained():
    missing = [op for op in ACTION_SPECS if not describe(op)]
    assert not missing, f"Explain these in action_help.py: {missing}"
    groups = {spec.group for spec in ACTION_SPECS.values()}
    assert not [g for g in groups if not group_help(g)], groups - set(GROUPS)


def test_the_explanations_are_short_plain_sentences():
    for op in ACTION_SPECS:
        text = describe(op)
        assert len(text) <= 120 and text[0].isupper() and text.endswith((".", ")")), (op, text)
        assert op not in text  # never the tool's id


def test_notes_files_and_projects_are_told_apart():
    assert ".md" in group_help("Notes") and "Files" in group_help("Notes")
    assert "Recycle Bin" in group_help("Files")
    assert "asks first" in group_help("Projects")


def test_action_rules_carry_the_explanation(client, auth):
    actions = client.get("/api/v1/action-policies?include_unavailable=true", headers=auth)
    rows = {a["operation"]: a for a in actions.json()["actions"]}
    assert rows["notes.find"]["description"].startswith("Search your notes")
    assert "Obsidian" in rows["notes.find"]["group_help"]
