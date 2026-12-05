import { ChevronDown, LoaderCircle, Search } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../lib/api";
import type { ToolTag } from "../types";

const GROUPS = { code: "Built-in helpers", read: "Source reads", action: "Connected actions", think: "AI reasoning" };

export function matchingTags(tags: ToolTag[], query: string) {
  const words = query.trim().toLocaleLowerCase();
  return tags.filter(tag => !words || `${tag.label} ${tag.id} ${tag.description} ${tag.result_contract ?? ''} ${(tag.parameters ?? []).join(' ')} ${(tag.required_capabilities ?? []).join(' ')}`.toLocaleLowerCase().includes(words));
}

/** Pure presentation: these are descriptions, never permission-grant switches. */
export function ToolTagList({ tags, query = "" }: { tags: ToolTag[]; query?: string }) {
  const found = matchingTags(tags, query);
  return <div className="tool-tag-groups">
    {(Object.entries(GROUPS) as [ToolTag["kind"], string][]).map(([kind, title]) => {
      const items = found.filter(tag => tag.kind === kind);
      return items.length ? <section key={kind} aria-label={title}><h4>{title}<span>{items.length}</span></h4><ul>{items.map(tag => <li key={tag.id}>
        <details className="tool-tag" data-available={tag.available}>
          <summary><span className="tool-tag-name">{tag.label}{!tag.available && <small>Needs setup</small>}</span><span className="tool-tag-cost">{tag.uses_model ? "Uses AI" : "Code · 0 AI calls"}</span><ChevronDown size={12} aria-hidden="true" /></summary>
          <div><code>{tag.id}</code><p>{tag.description}</p>
            {!!tag.parameters?.length && <p><strong>Filters &amp; fields</strong><br />{tag.parameters.join(' · ')}</p>}
            {!!tag.required_capabilities?.length && <p><strong>Required access</strong><br />{tag.required_capabilities.join(' · ')}</p>}
            {tag.risk && <p><strong>Operation</strong><br />{tag.risk === 'read' ? 'Read only' : tag.risk === 'high' ? 'Sensitive operation — saved scope and safety checks apply.' : 'Changes data or device state — saved scope applies.'}</p>}
            {tag.result_contract && <p><strong>Success means</strong><br />{tag.result_contract}</p>}
            {tag.retry_policy && <p><strong>If interrupted</strong><br />{tag.retry_policy === 'reconcile_before_retry' ? 'Check what happened before repeating this action. Uncertain changes are not automatically retried.' : 'A read may be retried after checking access again.'}</p>}
            {tag.approval_policy === 'always' && <p>This action always needs your confirmation.</p>}
            {tag.approval_policy === 'exact_scripts_or_trusted_project' && <p>Runs only reviewed scripts or scripts in a project you explicitly trust.</p>}
            {tag.blocked && <p className="tool-tag-blocked">{tag.blocked}</p>}</div>
        </details>
      </li>)}</ul></section> : null;
    })}
    {!found.length && <p className="tool-tag-note">No matching tools.</p>}
  </div>;
}

/** Uses the existing runtime's permission-filtered catalog, refreshed every time it opens. */
export function ToolCatalog({ crewId }: { crewId?: string }) {
  const [open, setOpen] = useState(false);
  const [tags, setTags] = useState<ToolTag[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    if (!open) return;
    let active = true;
    setTags(null); setError(null);
    void api.toolTags(crewId).then(result => { if (active) setTags(result.tags); }).catch(reason => {
      if (active) setError(reason instanceof Error ? reason.message : "Could not load tools.");
    });
    return () => { active = false; };
  }, [open, crewId, retry]);
  return <section className="tool-catalog" aria-label="Tools and action tags">
    <button type="button" className="tool-catalog-toggle" aria-expanded={open} onClick={() => setOpen(value => !value)}><span>Tools &amp; action tags</span><ChevronDown size={13} aria-hidden="true" /></button>
    {open && <div className="tool-catalog-content">
      <p className="tool-tag-note">Calendar availability, conditions, reads and action execution run as code. AI is used to understand, decide or write; cloud providers may charge for that. Safety reviews may also use AI. Crew and agent permissions still apply.</p>
      <label className="tool-tag-search"><Search size={13} aria-hidden="true" /><input aria-label="Find a tool" placeholder="Find a tool…" value={query} onChange={event => setQuery(event.target.value)} /></label>
      {error ? <p className="tool-tag-note" role="alert">{error} <button type="button" onClick={() => setRetry(value => value + 1)}>Retry</button></p> : tags ? <div className="tool-tag-scroll" tabIndex={0} aria-label="Available tool catalog"><ToolTagList tags={tags} query={query} /></div> : <p className="tool-tag-note" role="status"><LoaderCircle size={12} className="animate-spin" /> Loading tools…</p>}
    </div>}
  </section>;
}
