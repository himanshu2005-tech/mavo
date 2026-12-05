"""Every way an agent may say which email it answers, against a fake Gmail: each lands in the
conversation it answers, as an answer to the right email; anything that cannot be tied to the
original is refused, never sent as a separate new email."""

import asyncio
from types import SimpleNamespace
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

from mavo.google_actions import ActionRejected, GoogleActions

ME = "himu@example.com"


def message(gid, thread, header, sender, subject="Need for appointment", **extra):
    headers = [
        {"name": "Message-ID", "value": header},
        {"name": "From", "value": sender},
    ]
    if subject is not None:
        headers.append({"name": "Subject", "value": subject})
    if "references" in extra:
        headers.append({"name": "References", "value": extra["references"]})
    return {"id": gid, "threadId": thread, "payload": {"headers": headers}}


# One conversation: the request, a follow-up, and the person's own earlier reply, newest last.
MAIL = {
    "m1": message("m1", "t1", "<a1@mail.gmail.com>", "Mavo Dev <hello.mavodev@gmail.com>"),
    "m3": message(
        "m3",
        "t1",
        "<a3@mail.gmail.com>",
        "Mavo Dev <hello.mavodev@gmail.com>",
        "Re: Need for appointment",
        references="<a1@mail.gmail.com> <a2@mail.gmail.com>",
    ),
    "m2": message("m2", "t1", "<a2@mail.gmail.com>", f"Himu <{ME}>", "Re: Need for appointment"),
    # Another conversation with someone else.
    "x1": message("x1", "t9", "<other@example.com>", "Priya <priya@example.com>", "Lunch"),
    # An email with no subject.
    "n1": message("n1", "t5", "<nosubj@example.com>", "Anu <anu@example.com>", None),
    # A subject that tries to add a header.
    "bad": message(
        "bad", "t6", "<bad@example.com>", "X <x@example.com>", "Hi\r\nBcc: evil@example.com"
    ),
}
THREADS = {
    "t1": ["m1", "m3", "m2"],
    "t9": ["x1"],
    "t5": ["n1"],
    "t6": ["bad"],
}


class Reply:
    def __init__(self, body=None, status=200):
        self.body, self.status_code, self.is_error = body or {}, status, status >= 400

    def json(self):
        return self.body


def gmail(asked):
    async def request(service, capability, method, path, *a, **k):
        asked.append(unquote(path))
        where = urlsplit(path)
        parts = where.path.strip("/").split("/")  # users, me, messages|threads, [id]
        if parts[2] == "messages" and len(parts) == 3:
            query = parse_qs(where.query).get("q", [""])[0]
            found = []
            if query.startswith("rfc822msgid:"):
                wanted = "<" + query.split(":", 1)[1] + ">"
                found = [m for m in MAIL.values() if m["payload"]["headers"][0]["value"] == wanted]
            elif "from:hello.mavodev@gmail.com" in query and "Need for appointment" in query:
                found = [MAIL["m3"]]
            elif query.startswith("from:hello.mavodev@gmail.com -in:sent"):
                found = [MAIL["m3"]]  # their latest email, whatever its subject
            return Reply({"messages": [{"id": m["id"], "threadId": m["threadId"]} for m in found]})
        if parts[2] == "messages":
            return Reply(MAIL[parts[3]]) if parts[3] in MAIL else Reply(status=404)
        if parts[2] == "threads":
            ids = THREADS.get(parts[3])
            return Reply({"messages": [MAIL[i] for i in ids]}) if ids else Reply(status=404)
        return Reply(status=404)

    return request


def resolve(args):
    asked: list[str] = []
    me = SimpleNamespace(request=gmail(asked), own_address=lambda: ME)
    me.find_thread = lambda a, action, h: GoogleActions.find_thread(me, a, action, h)
    return asyncio.run(GoogleActions.reply_headers(me, args, None)), asked


BASE = {"to": "hello.mavodev@gmail.com", "subject": "Re: Need for appoinment", "body": "Hi"}


@pytest.mark.parametrize(
    "named, answers",
    [
        ({"reply_to_message_id": "m1"}, "<a1@mail.gmail.com>"),  # Gmail's id
        ({"reply_to_message_id": "<a1@mail.gmail.com>"}, "<a1@mail.gmail.com>"),  # its header
        ({"reply_to_message_id": "a1@mail.gmail.com"}, "<a1@mail.gmail.com>"),  # no brackets
        ({"in_reply_to": "<a1@mail.gmail.com>"}, "<a1@mail.gmail.com>"),  # header, no thread
        (  # the failure seen: the header as Gmail's id, with the right thread
            {
                "thread_id": "t1",
                "in_reply_to": "<a1@mail.gmail.com>",
                "reply_to_message_id": "<a1@mail.gmail.com>",
            },
            "<a1@mail.gmail.com>",
        ),
        ({"reply_to_message_id": "t1"}, "<a3@mail.gmail.com>"),  # the thread's id as the id
        ({"thread_id": "t1"}, "<a3@mail.gmail.com>"),  # only the thread
        ({}, "<a3@mail.gmail.com>"),  # only "Re:" (misspelt) and the address
        ({"subject": "Re: Need for appointment"}, "<a3@mail.gmail.com>"),  # spelt right
        ({"reply_to_message_id": "invented", "thread_id": "t1"}, "<a3@mail.gmail.com>"),
        ({"thread_id": "wrong", "in_reply_to": "<a1@mail.gmail.com>"}, "<a1@mail.gmail.com>"),
        ({"thread_id": "<a1@mail.gmail.com>"}, "<a1@mail.gmail.com>"),  # header as the thread
        ({"thread_id": " t1 "}, "<a3@mail.gmail.com>"),  # stray spaces
    ],
)
def test_every_way_of_naming_the_email_replies_in_its_conversation(named, answers):
    (thread, in_reply_to, references, subject), _ = resolve({**BASE, **named})
    assert thread == "t1"  # in the conversation, never a new email
    assert in_reply_to == answers
    assert references.split()[-1] == answers
    assert subject.startswith("Re: Need for appointment")  # the original's subject


def test_a_reply_to_the_thread_answers_the_other_person_not_the_persons_own_last_email():
    (_, in_reply_to, references, _), _ = resolve({**BASE, "thread_id": "t1"})
    assert in_reply_to == "<a3@mail.gmail.com>"  # m2, newest, is the person's own reply
    assert references.split() == ["<a1@mail.gmail.com>", "<a2@mail.gmail.com>", "<a3@mail.gmail.com>"]


def test_an_email_with_no_subject_is_still_answered_in_its_conversation():
    (thread, in_reply_to, _, subject), _ = resolve(
        {"to": "anu@example.com", "subject": "Re: Your question", "reply_to_message_id": "n1"}
    )
    assert (thread, in_reply_to, subject) == ("t5", "<nosubj@example.com>", "Re: Your question")


def test_an_email_that_is_not_a_reply_stays_a_new_email():
    (thread, in_reply_to, references, subject), asked = resolve(
        {"to": "priya@example.com", "subject": "Hello", "body": "Hi"}
    )
    assert (thread, in_reply_to, references, subject) == (None, None, None, None)
    assert not asked  # Gmail not even asked


@pytest.mark.parametrize(
    "named, why",
    [
        ({"reply_to_message_id": "invented"}, "could not be verified"),  # nothing to find
        (  # a header from another conversation, with this one's thread
            {"thread_id": "t1", "in_reply_to": "<other@example.com>"},
            "does not match",
        ),
        ({"reply_to_message_id": "m1", "thread_id": "t9"}, "do not agree"),
        ({"reply_to_message_id": "bad"}, "subject could not be verified"),
        (  # the header and the id name two different emails
            {"reply_to_message_id": "<a1@mail.gmail.com>", "in_reply_to": "<a3@mail.gmail.com>"},
            "does not match",
        ),
    ],
)
def test_a_reply_that_cannot_be_tied_to_its_email_is_refused_not_sent_alone(named, why):
    args = {"to": "someone@example.com", "subject": "Re: Unknown", "body": "Hi", **named}
    with pytest.raises(ActionRejected) as refused:
        resolve(args)
    assert why in str(refused.value) and "Nothing was sent" in str(refused.value)


def test_a_re_subject_with_no_email_behind_it_is_refused():
    with pytest.raises(ActionRejected) as refused:
        resolve({"to": "nobody@example.com", "subject": "Re: Never sent", "body": "Hi"})
    assert "could not be identified" in str(refused.value)


# -- the planner's side (three_stage.in_thread) ---------------------------------------------------

RUN = {
    "m1": {
        "id": "m1",
        "thread_id": "t1",
        "rfc_message_id": "<a1@mail.gmail.com>",
        "sender": "Mavo Dev <hello.mavodev@gmail.com>",
        "subject": "Need for appoinment",
        "internal_date": "1000",
    },
    "m3": {
        "id": "m3",
        "thread_id": "t1",
        "rfc_message_id": "<a3@mail.gmail.com>",
        "sender": "Mavo Dev <hello.mavodev@gmail.com>",
        "subject": "Re: Need for appoinment",
        "internal_date": "3000",
    },
    "x1": {
        "id": "x1",
        "thread_id": "t9",
        "rfc_message_id": "<other@example.com>",
        "sender": "Priya <priya@example.com>",
        "subject": "Lunch",
        "internal_date": "2000",
    },
}


@pytest.mark.parametrize(
    "planned, gmail_id",
    [
        ({"reply_to": "m1"}, "m1"),
        ({"reply_to": "<a1@mail.gmail.com>"}, "m1"),
        ({"reply_to": "a1@mail.gmail.com"}, "m1"),
        ({"reply_to": " M1 "}, "m1"),
        ({"reply_to_message_id": "<a1@mail.gmail.com>", "thread_id": "t1"}, "m1"),
        ({"in_reply_to": "<a1@mail.gmail.com>"}, "m1"),
        ({"reply_to": "t1"}, "m3"),  # the thread: its newest email
        ({"thread_id": "t1"}, "m3"),
        ({"to": "Mavo Dev <hello.mavodev@gmail.com>"}, "m3"),  # only the address: the newest
        ({"to": "priya@example.com", "subject": "Re: Lunch"}, "x1"),
    ],
)
def test_the_planner_may_name_the_email_any_way(planned, gmail_id):
    from mavo.three_stage import in_thread

    args = {"subject": "whatever", "body": "Hi", **planned}
    in_thread(args, RUN)
    email = RUN[gmail_id]
    assert args["reply_to_message_id"] == gmail_id
    assert args["thread_id"] == email["thread_id"]
    assert args["in_reply_to"] == email["rfc_message_id"]
    assert args["subject"].casefold().startswith("re: ")
    assert "reply_to" not in args


def test_an_unknown_header_from_the_planner_is_never_sent_as_gmails_id():
    from mavo.three_stage import in_thread

    args = {"reply_to": "<unknown@mail.gmail.com>", "thread_id": "t7", "to": "a@b.co"}
    in_thread(args, RUN)
    assert "reply_to_message_id" not in args
    assert args["in_reply_to"] == "<unknown@mail.gmail.com>" and args["thread_id"] == "t7"
