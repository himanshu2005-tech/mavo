"""Real MIME and fake Gmail only: never sends mail or reads the user's attachments."""

import base64
import json
from email import policy
from email.parser import BytesParser

import pytest

from mavo.action_inputs import SendMail
from tests.test_actions import action_env, propose  # noqa: F401


def original():
    return {
        "id": "original",
        "threadId": "conversation",
        "payload": {
            "headers": [
                {"name": "Message-ID", "value": "<original@example.com>"},
                {"name": "References", "value": "<earlier@example.com>"},
                {"name": "Subject", "value": "Application documents"},
            ]
        },
    }


@pytest.mark.parametrize("operation", ["gmail.send", "gmail.draft"])
def test_attachment_reply_preserves_original_subject_and_top_level_headers(
    action_env, tmp_path, monkeypatch, operation
):
    import mavo.knowledge_files as files

    client, auth, _, state = action_env
    monkeypatch.setattr(files, "ACTIVE", tmp_path)
    files.add(tmp_path, "Resume.pdf", b"%PDF-1.4 example")
    state["items"]["/gmail/v1/users/me/messages/original"] = original()
    action_id = propose(
        action_env,
        operation,
        {
            "to": "recipient@example.com",
            "subject": "Model changed this subject",
            "body": "Please see attached.",
            "reply_to": "original",
            "attachments": ["Resume.pdf"],
        },
    )
    row = next(
        a for a in client.get("/api/v1/actions", headers=auth).json() if a["id"] == action_id
    )
    assert row["status"] == "completed", row
    data = json.loads(state["writes"][-1].content)
    data = data["message"] if operation == "gmail.draft" else data
    assert data["threadId"] == "conversation"
    mime = BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(data["raw"]))
    assert str(mime["Subject"]) == "Re: Application documents"
    assert str(mime["In-Reply-To"]) == "<original@example.com>"
    assert str(mime["References"]) == "<earlier@example.com> <original@example.com>"
    assert [(a.get_filename(), a.get_payload(decode=True)) for a in mime.iter_attachments()] == [
        ("Resume.pdf", b"%PDF-1.4 example")
    ]


@pytest.mark.parametrize(
    "failure", ["missing", "wrong_thread", "no_message_id", "bad_subject", "forged_reference"]
)
def test_explicit_reply_never_silently_sends_a_new_email(action_env, failure):
    client, auth, _, state = action_env
    source = original()
    args = {
        "to": "recipient@example.com",
        "subject": "Re: Application documents",
        "body": "Answer",
        "reply_to_message_id": "original",
    }
    if failure == "wrong_thread":
        args["thread_id"] = "wrong"
    if failure == "no_message_id":
        source["payload"]["headers"][0]["value"] = "not-an-rfc-message-id"
    if failure == "bad_subject":
        source["payload"]["headers"][2]["value"] = "Subject\r\nBcc: attacker@example.com"
    if failure == "forged_reference":
        args["in_reply_to"] = "<unrelated@example.com>"
    if failure != "missing":
        state["items"]["/gmail/v1/users/me/messages/original"] = source
    action_id = propose(action_env, "gmail.send", args)
    row = next(
        a for a in client.get("/api/v1/actions", headers=auth).json() if a["id"] == action_id
    )
    assert row["status"] == "failed", row
    assert "Nothing was sent" in row["error"], row
    assert not state["writes"]


def test_reply_alias_and_header_validation():
    from pydantic import ValidationError

    base = {"to": "recipient@example.com", "subject": "Hello", "body": "Answer"}
    assert SendMail(**base, reply_to="message1").reply_to_message_id == "message1"
    for target in ("abc\r\nBcc: other@example.com", "bad\x00target"):
        with pytest.raises(ValidationError):
            SendMail(**base, reply_to_message_id=target)


def test_a_message_id_header_given_as_gmails_id_still_replies_in_that_thread(action_env):
    """An agent answering an appointment request gave the email's "<...@mail.gmail.com>" header
    where Gmail's own id goes: it was looked up as an id, not found, and the reply was refused
    ("The original email could not be verified"). The header names the email; its thread finds
    it, and the reply answers that email even when a later one is in the conversation."""
    client, auth, _, state = action_env
    later = {
        "id": "later",
        "threadId": "conversation",
        "payload": {
            "headers": [
                {"name": "Message-ID", "value": "<later@example.com>"},
                {"name": "Subject", "value": "Re: Application documents"},
            ]
        },
    }
    state["items"]["/gmail/v1/users/me/threads/conversation"] = {
        "id": "conversation",
        "messages": [original(), later],
    }
    action_id = propose(
        action_env,
        "gmail.send",
        {
            "to": "recipient@example.com",
            "subject": "Re: Need for appointment",
            "body": "Saturday 9 AM works.",
            "thread_id": "conversation",
            "in_reply_to": "<original@example.com>",
            "reply_to_message_id": "<original@example.com>",
        },
    )
    row = next(
        a for a in client.get("/api/v1/actions", headers=auth).json() if a["id"] == action_id
    )
    assert row["status"] == "completed", row
    data = json.loads(state["writes"][-1].content)
    assert data["threadId"] == "conversation"  # in the conversation, not a new email
    mime = BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(data["raw"]))
    assert str(mime["In-Reply-To"]) == "<original@example.com>"  # the email it answers
    assert str(mime["Subject"]) == "Re: Application documents"


def test_the_planner_may_name_the_email_it_answers_by_any_of_its_ids():
    from mavo.three_stage import in_thread

    emails = {
        "18c2": {
            "id": "18c2",
            "thread_id": "1a21",
            "rfc_message_id": "<CAAcH-3b@mail.gmail.com>",
            "sender": "Mavo Dev <hello.mavodev@gmail.com>",
            "subject": "Need for appoinment",
        }
    }
    for named in ("18c2", "<CAAcH-3b@mail.gmail.com>", "1a21"):
        args = {"reply_to": named, "subject": "Re: something else", "body": "Hi"}
        in_thread(args, emails)
        assert args["reply_to_message_id"] == "18c2", named
        assert args["thread_id"] == "1a21"
        assert args["in_reply_to"] == "<CAAcH-3b@mail.gmail.com>"
        assert args["to"] == "hello.mavodev@gmail.com"
        assert args["subject"] == "Re: Need for appoinment"
    # A header for an email this run never read is never sent as Gmail's id.
    args = {"reply_to": "<unknown@mail.gmail.com>", "thread_id": "t7", "to": "a@b.co"}
    in_thread(args, emails)
    assert "reply_to_message_id" not in args and args["in_reply_to"] == "<unknown@mail.gmail.com>"
