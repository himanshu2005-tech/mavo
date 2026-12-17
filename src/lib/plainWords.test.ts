import { expect, it } from "vitest";
import { actionName, humanize, plainText } from "./plainWords";

it("names every action in everyday words, never its internal name", () => {
  expect(actionName("gmail.send")).toBe("Send an email");
  expect(actionName("calendar.create")).toBe("Add an event");
  expect(actionName("github.create_issue")).toBe("Open a GitHub issue");
  expect(actionName("send_mail")).toBe("Send mail");  // one a model made up
  expect(humanize("createEvent")).toBe("Create event");
});

it("says technical names in a sentence plainly, and leaves links and addresses alone", () => {
  expect(plainText("I'll use send_mail to reply.")).toBe("I'll use send mail to reply.");
  expect(plainText("It needs gmail.send for this.")).toBe("It needs send an email for this.");
  expect(plainText("Action browser.open: completed")).toBe("Open a web page: completed");
  expect(plainText("See https://example.com/send_mail/gmail.send")).toBe("See https://example.com/send_mail/gmail.send");
  expect(plainText("Mail me at send_mail@example.com")).toBe("Mail me at send_mail@example.com");
  expect(plainText("Opened report_draft.pdf")).toBe("Opened report_draft.pdf");
  expect(plainText("Nothing technical here.")).toBe("Nothing technical here.");
});

it("says app actions in plain words, even one not listed yet", () => {
  expect(actionName("notion.search")).toBe("Search Notion");
  expect(actionName("notion.create_page")).toBe("Add a Notion page");
  expect(actionName("whatsapp.send_message")).toBe("Send a WhatsApp message");
  expect(actionName("notion.archive_page")).toBe("Archive page in Notion");
  expect(plainText("It used notion.search, notion.fetch and notion.create_page.")).not.toMatch(/notion\./);
});
