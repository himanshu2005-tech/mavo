import type { GoogleCapability } from "../types";

export const permissionLabels: Record<GoogleCapability, string> = {
  "gmail:read": "See who emailed you and the subject", "gmail:body": "Read your emails",
  "gmail:send": "Send emails", "gmail:modify": "Write drafts, archive, mark as read, delete emails",
  "calendar:read": "See your calendar", "calendar:write": "Add, change and delete calendar events",
  "tasks:read": "See your to-do list", "tasks:write": "Add, change, tick off and delete to-dos",
  "drive:read": "See your Google Drive file names (not what is inside)",
  "contacts:read": "See your contacts",
  "youtube:read": "See new videos from channels you follow, and videos you liked",
};
export function PermissionPicker({ value, onChange, suggested = [], disabled = false, allowed, showPolicyHint = true }: {
  value: GoogleCapability[]; onChange: (value: GoogleCapability[]) => void;
  suggested?: GoogleCapability[]; disabled?: boolean; allowed?: GoogleCapability[];
  showPolicyHint?: boolean;
}) {
  return <div className="space-y-3">{(["gmail", "calendar", "tasks", "drive", "contacts", "youtube"] as const).filter(service => !allowed || allowed.some(id => id.startsWith(service+":"))).map(service => <fieldset key={service} disabled={disabled} className="rounded-xl border border-line p-4"><legend className="px-1 text-xs font-semibold text-zinc-200">{{ gmail: "Gmail", calendar: "Google Calendar", tasks: "Google Tasks", drive:"Google Drive",contacts:"Google Contacts", youtube:"YouTube" }[service]}</legend><div className="space-y-3">{(Object.keys(permissionLabels) as GoogleCapability[]).filter(id => id.startsWith(service + ":") && (!allowed || allowed.includes(id))).map(id => <label className="flex items-start gap-3 text-xs leading-5 text-zinc-400" key={id}><input type="checkbox" className="mt-1" checked={value.includes(id)} onChange={e => onChange(e.target.checked ? [...value, id] : value.filter(v => v !== id))} /><span>{permissionLabels[id]}{suggested.includes(id) && <span className="ml-2 text-[10px] text-mint">Suggested</span>}{showPolicyHint && /:(send|modify|write)$/.test(id) && <span className="block text-[10px] text-zinc-500">It still follows your Action rules.</span>}</span></label>)}</div></fieldset>)}</div>;
}
