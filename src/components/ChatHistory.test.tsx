import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ChatDialog, ChatHistory } from "./ChatHistory";

const chat={id:"chat",title:"My conversation",messages:[],created_at:"now",updated_at:"now"};
const noop=()=>{};
describe("chat history controls",()=>{
  it("shows New chat, history, selection and compact rename/delete controls",()=>{
    const html=renderToStaticMarkup(<ChatHistory chats={[chat]} activeId="chat" pending={{}} disabled={false} onNew={noop} onSelect={noop} onRename={noop} onDelete={noop}/>);
    expect(html).toContain("New chat");expect(html).toContain("My conversation");
    expect(html).toContain('aria-current="page"');expect(html).toContain('aria-label="Rename My conversation"');
    expect(html).toContain('aria-label="Delete My conversation"');expect(html).not.toMatch(/<select|AIRouter|Minimax/);
  });
  it("shows a per-chat loading indicator and disables deletion while sending",()=>{
    const html=renderToStaticMarkup(<ChatHistory chats={[chat]} activeId="chat" pending={{chat:"Hello"}} disabled={false} onNew={noop} onSelect={noop} onRename={noop} onDelete={noop}/>);
    expect(html).toContain("animate-spin");
    expect(html).toMatch(/aria-label="Delete My conversation" disabled/);
  });
  it("requires explicit deletion and explains that Crew are preserved",()=>{
    const html=renderToStaticMarkup(<ChatDialog mode="delete" chat={chat} title={chat.title} busy={false} error={null} onTitle={noop} onCancel={noop} onConfirm={noop}/>);
    expect(html).toContain('role="dialog"');expect(html).toContain("cannot be undone");
    expect(html).toContain("Crew and their permissions will not be deleted");expect(html).toContain("Cancel");
    expect(html).toContain("instructions and schedules stay saved");
    expect(html).toContain("agent sidebar");
  });
  it("keeps full long titles accessible without oversized native tooltips",()=>{
    const title="Make an agent that checks my mail and plans my day ".repeat(8);
    const html=renderToStaticMarkup(<ChatHistory chats={[{...chat,title}]} activeId="chat" pending={{}} disabled={false} onNew={noop} onSelect={noop} onRename={noop} onDelete={noop}/>);
    expect(html).toContain(`aria-label="${title}"`);
    expect(html).toContain('class="chat-history-title truncate"');
    expect(html).not.toContain('title="');
  });
});

describe("a chat kept with its agent",()=>{
  it("can't be deleted while the agent it made or changed exists, and says why",async()=>{
    const { keptFor } = await import("./ChatHistory");
    const made={...chat,planning_crew_id:"a"};
    expect(keptFor(made,[{id:"a",name:"Credit Watch"}])).toEqual(["Credit Watch"]);
    expect(keptFor({...chat,planning_crew_ids:["gone","b"]},[{id:"b",name:"Brief"}])).toEqual(["Brief"]);
    expect(keptFor(made,[])).toEqual([]);
    const html=renderToStaticMarkup(<ChatHistory chats={[made]} activeId={null} pending={{}} disabled={false} onNew={noop} onSelect={noop} onRename={noop} onDelete={noop} crews={[{id:"a",name:"Credit Watch"}]}/>);
    expect(html).toContain("Kept with Credit Watch. Delete the agent first to delete this chat.");
    expect(html).not.toContain('aria-label="Delete My conversation"');
    // Once the agent is deleted, the chat can be.
    expect(renderToStaticMarkup(<ChatHistory chats={[made]} activeId={null} pending={{}} disabled={false} onNew={noop} onSelect={noop} onRename={noop} onDelete={noop} crews={[]}/>)).toContain('aria-label="Delete My conversation"');
  });
});
