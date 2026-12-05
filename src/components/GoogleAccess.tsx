import { CalendarDays, Contact, HardDrive, ListChecks, Mail, Youtube } from "lucide-react";

type Service = {
  id: string;
  name: string;
  Icon: typeof Mail;
  /** What Mavo can do there, each with the Google permission it needs. */
  can: { label: string; needs: string }[];
  /** A limit worth saying plainly. */
  limit?: string;
};

const SERVICES: Service[] = [
  { id: "gmail", name: "Gmail", Icon: Mail, can: [
    { label: "Read", needs: "gmail:read" }, { label: "Read full emails", needs: "gmail:body" }, { label: "Draft", needs: "gmail:modify" }, { label: "Send", needs: "gmail:send" },
    { label: "Archive", needs: "gmail:modify" }, { label: "Mark read", needs: "gmail:modify" }, { label: "Move to bin", needs: "gmail:modify" }] },
  { id: "calendar", name: "Calendar", Icon: CalendarDays, can: [
    { label: "Read", needs: "calendar:read" }, { label: "Add", needs: "calendar:write" }, { label: "Change", needs: "calendar:write" }, { label: "Delete", needs: "calendar:write" }] },
  { id: "tasks", name: "Tasks", Icon: ListChecks, can: [
    { label: "Read", needs: "tasks:read" }, { label: "Add", needs: "tasks:write" }, { label: "Change", needs: "tasks:write" }, { label: "Delete", needs: "tasks:write" }] },
  { id: "drive", name: "Drive", Icon: HardDrive, can: [{ label: "See file names and links", needs: "drive:read" }],
    limit: "No file contents, no changes." },
  { id: "contacts", name: "Contacts", Icon: Contact, can: [{ label: "Read names, emails and phone numbers", needs: "contacts:read" }] },
  { id: "youtube", name: "YouTube", Icon: Youtube, can: [{ label: "Read subscriptions and liked videos", needs: "youtube:read" }] },
];

/** What Mavo can do with Google, service by service: what it asks for before connecting, and
 *  what was allowed once connected (`granted`). Deleting or sending still follows "How agents
 *  act", and each agent only gets what it is given. */
export function GoogleAccess({ granted }: { granted?: string[] }) {
  const has = (needs: string) => !granted || granted.includes(needs);
  const shown = SERVICES
    .map(service => ({ ...service, can: service.can.filter(c => has(c.needs)) }))
    .filter(service => service.can.length > 0);
  if (!shown.length) return <p className="google-access-empty">Nothing allowed yet.</p>;
  return <ul className="google-access" aria-label="What Mavo can do with Google">
    {shown.map(({ id, name, Icon, can, limit }) => <li key={id}>
      <span className="google-access-icon" aria-hidden="true"><Icon size={16} /></span>
      <div className="google-access-body">
        <b>{name}</b>
        <div className="google-access-tags">{[...new Set(can.map(c => c.label))].map(label => <span key={label}>{label}</span>)}</div>
        {limit && <small>{limit}</small>}
      </div>
    </li>)}
  </ul>;
}
