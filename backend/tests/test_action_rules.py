

def test_every_action_has_plain_words_on_the_screen():
    """The desktop says each action in everyday words (src/lib/plainWords.ts): an action added
    here without them showed its internal name ("notion.search") to the person."""
    import re
    from pathlib import Path

    from mavo.action_registry import CATALOG

    words = (Path(__file__).resolve().parents[2] / "src" / "lib" / "plainWords.ts").read_text(
        encoding="utf-8"
    )
    named = set(re.findall(r'"([a-z_]+\.[a-z_]+)":', words))
    assert sorted(set(CATALOG) - named) == []
