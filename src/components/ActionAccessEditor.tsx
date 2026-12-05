import { useId, useState } from "react";
import { RUN_TOOLS, scopeField } from "../lib/actionRuleInput";

export interface ActionRule { enabled: boolean; mode: "restricted" | "unrestricted"; folders: string[]; domains: string[]; apps: string[]; recipients: string[];repositories?:string[];
  /** Ask me first: it always waits for the person's OK, even when allowed. */ ask?: boolean }
export function emptyRule(): ActionRule { return {enabled:false,mode:"restricted",folders:[],domains:[],apps:[],recipients:[],repositories:[],ask:false}; }

/** "Ask me first", for an action that cannot be undone or reaches other people: on, it waits for
 *  the person's OK every time; off, once allowed, it just does it. */
export function AskFirst({ on, onChange, disabled, label='Ask me first' }: { on: boolean; onChange: (on: boolean) => void; disabled?: boolean;label?:string }) {
  return <div className="ask-first"><span><b>{label}</b><small>{on ? "Wait for my confirmation each time." : "Run under saved access. Safety checks still apply."}</small></span>
    <button type="button" role="switch" aria-checked={on} aria-label={label} disabled={disabled} className="resource-switch" onClick={() => onChange(!on)}><span /></button></div>;
}

type Access = "blocked" | "restricted" | "unrestricted";
type Field = NonNullable<ReturnType<typeof scopeField>>;

// The three choices, in words for what is being limited ("Only people you list", "Anyone").
const LIMITED: Record<Field, [string, string, string]> = {
  recipients: ["Only people you list", "Anyone", "It may write only to the people below."],
  folders: ["Only folders you choose", "Any folder", "It may work only in the folders below."],
  domains: ["Only sites you list", "Any site", "It may open only the sites below."],
  apps: ["Only apps you list", "Any app", "It may use only the apps below."],
  repositories: ["Only repos you list", "Any repo", "It may work only in the repositories below."],
};

/** Whether an agent may take an action, and within what: Off, with limits, or without. Three
 *  plain buttons with a line saying what the choice means (it was a bare dropdown: "Allow
 *  with limits", "Allow without limits"). */
export function ActionAccessEditor({operation,value,onChange,canAsk=false}: {operation:string;value:ActionRule;onChange:(value:ActionRule)=>void;/** It cannot be undone: offer Ask me first. */canAsk?:boolean}) {
  const field=scopeField(operation);
  const project=operation.startsWith("project.");
  const id=useId();
  const [text,setText]=useState(field?(value[field]??[]).join("\n"):"");
  const access:Access=!value.enabled?"blocked":value.mode;
  function update(next:Access,scope=text) { const entries=scope.split(/\r?\n/).map(v=>v.trim()).filter(Boolean);onChange({...value,enabled:next!=="blocked",mode:next==="unrestricted"?"unrestricted":"restricted",...(field?{[field]:next==="unrestricted"?[]:entries}:{})}); }
  // Running a script with limits means choosing its tools: start from the two that exist.
  function choose(next:Access) { if(next==="restricted"&&operation==="project.run"&&!text.trim()){const tools=RUN_TOOLS.join("\n");setText(tools);update(next,tools);}else update(next); }
  const words=field?LIMITED[field]:["Allow","",""];
  const options:[Access,string][]=field?[["blocked","Off"],["restricted",words[0]],["unrestricted",words[1]]]:[["blocked","Off"],["unrestricted","Allow"]];
  const shown:Access=!field&&access==="restricted"?"unrestricted":access;
  const said={
    blocked:"It can't do this.",
    restricted:words[2],
    unrestricted:field?"No limits of your own. Mavo's safety checks still apply.":"It may do this. Mavo's safety checks still apply.",
  }[shown]+(operation==="project.run"&&shown!=="blocked"?" Each run still waits for your OK.":"");
  const labels={folders:project?"Where projects are kept (optional)":"Folders",domains:"Sites (exact names, like example.com)",apps:operation==="project.run"?"Tools that may run scripts":"Apps (program names, like notepad.exe)",recipients:"People (email addresses)",repositories:"Repositories (owner/name)"};
  const examples={folders:project?"D:\\Mavo Projects":"D:\\Projects\\MyProject",domains:"example.com\nwww.example.com",apps:operation==="project.run"?RUN_TOOLS.join("\n"):"notepad.exe",recipients:"person@example.com",repositories:"owner/project"};
  const hint=operation==="project.create"?"Leave empty for Documents\\Mavo Projects. The other project actions follow this folder.":operation==="project.run"?"python.exe and blender.exe only.":"One per line.";
  return <div className="access-choice">
    <div className="segmented" role="radiogroup" aria-label={operation+" access"} aria-describedby={id}>
      {options.map(([key,label])=><button key={key} type="button" role="radio" aria-checked={shown===key} aria-pressed={shown===key} data-choice={key} onClick={()=>choose(key)}>{label}</button>)}
    </div>
    <p id={id} className="access-said" data-choice={shown}>{said}</p>
    {access==="restricted"&&field&&<label className="access-limits">{labels[field]}<textarea className="form-control" rows={2} value={text} onChange={e=>{setText(e.target.value);update(access,e.target.value);}} placeholder={examples[field]}/><span>{hint}</span></label>}
    {canAsk && value.enabled && <AskFirst on={!!value.ask} onChange={ask => onChange({ ...value, ask })} />}
  </div>;
}
