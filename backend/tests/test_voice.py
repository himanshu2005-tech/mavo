"""How Mavo sounds reading an alert aloud: the person's choices of Windows' own voices, kept so the
desktop alert and the app agree. Nothing is downloaded and no voice model is shipped."""

from pathlib import Path


def test_voice_choices_are_kept_and_never_louder_than_full(client, auth):
    now = client.get("/api/v1/voice", headers=auth).json()
    assert now == {"voice": "", "volume": 1.0, "speed": 1.0, "auto": False}
    picked = client.put(
        "/api/v1/voice",
        headers=auth,
        json={"voice": "Microsoft Aria Online (Natural)", "speed": 1.2, "auto": True},
    ).json()
    assert picked == {
        "voice": "Microsoft Aria Online (Natural)",
        "volume": 1.0,
        "speed": 1.2,
        "auto": True,
    }
    assert client.put("/api/v1/voice", headers=auth, json={"volume": 0.5}).json()["volume"] == 0.5
    assert client.put("/api/v1/voice", headers=auth, json={"volume": 2}).status_code == 422
    assert client.put("/api/v1/voice", headers=auth, json={"level": "best"}).status_code == 422
    assert client.post("/api/v1/voice/say", headers=auth, json={"text": "x"}).status_code in {
        404,
        405,
    }


def test_no_voice_engine_or_model_with_a_restrictive_licence_is_used():
    """A downloaded voice model needed GPL-3.0 parts (phonemizer, espeak-ng): it was removed."""
    root = Path(__file__).resolve().parents[1]
    shipped = (root / "pyproject.toml").read_text(encoding="utf-8")
    package = (root.parent / "scripts" / "package-backend.ps1").read_text(encoding="utf-8")
    for name in ("kokoro", "phonemizer", "espeak", "onnxruntime"):
        assert name not in shipped and name not in package
    code = "\n".join(p.read_text(encoding="utf-8") for p in (root / "src" / "mavo").glob("*.py"))
    assert "kokoro" not in code.lower().replace("no voice model of anyone else", "")
