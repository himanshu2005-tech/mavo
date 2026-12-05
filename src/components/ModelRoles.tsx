import { Plus, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { looksLight } from "../lib/modelSize";
import { RouteForm } from "../pages/SettingsPage";
import { useAppStore } from "../store/app";
import type { ModelRoute } from "../types";

type Role = "core" | "agents";

const ROLES: Record<Role, { title: string; what: string; hint: string }> = {
  core: { title: "Mavo Core", what: "The assistant you talk to. It plans your agents' work. Pick your best model.", hint: "e.g. gpt-5" },
  agents: { title: "Your agents", what: "The helpers that do the daily jobs, like reading mail and web pages. A cheaper model is fine.", hint: "e.g. gpt-5-mini" },
};

/** The two jobs a model does in Mavo, side by side and quiet: a title, one line, the picker.
 *  Any model works for either; one can do both. Nothing is sent to a model here. The list is
 *  always Mavo's own, reloaded after every change, so a removed model never lingers. */
export function ModelRoles({ onChange }: { routes?: ModelRoute[]; onChange?: (roles: { core: string | null; agents: string | null }) => void }) {
  const routes = useAppStore(s => s.routes);
  const [chosen, setChosen] = useState<{ core: string | null; agents: string | null }>({ core: null, agents: null });
  const [adding, setAdding] = useState<Role | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ownForAgents, setOwnForAgents] = useState(false);  // unticked "Same as Mavo Core"
  // A model just added is tried once (one short message), so a wrong name or key shows now.
  const [tried, setTried] = useState<Partial<Record<Role, { busy?: boolean; ok?: boolean; text: string }>>>({});
  async function addAndTry(role: Role, route: ModelRoute) {
    setTried(t => ({ ...t, [role]: { busy: true, text: "Testing…" } }));
    await reload();
    try {
      const result = await api.testRoute(route.id);
      setTried(t => ({ ...t, [role]: { ok: true, text: `It works (${(result.latency_ms / 1000).toFixed(1)}s)` } }));
      await pick(role, route.id);
    } catch (e) {
      const said = e instanceof Error ? e.message : "";
      const provider = route.provider === "airouter" ? "AIRouter" : route.name;
      if (/\(5\d\d\)/.test(said)) {
        // The provider's own servers failed (502, 503…): not the person's name or key. It is
        // kept, so setup is not stuck on someone else's outage.
        setTried(t => ({ ...t, [role]: { ok: false, text: `${provider} isn't answering right now, so it couldn't be tested. Its servers have a problem, not your setup. Try Test again later.` } }));
        await pick(role, route.id);
      } else {
        setTried(t => ({ ...t, [role]: { ok: false, text: `No reply: ${said || "no answer"}. Check the model name and key.` } }));
      }
    }
  }
  async function reload() {
    try { useAppStore.getState().setRoutes(await api.routes()); } catch { /* the list stays as it was */ }
    try {
      const [core, agents] = await Promise.all([api.planningRoute(), api.agentsModel()]);
      setChosen({ core: core.route_id, agents: agents.route_id });
      if (agents.route_id) setOwnForAgents(true);
    } catch { /* nothing chosen yet */ }
  }
  useEffect(() => { void reload(); }, []);
  useEffect(() => { onChange?.(chosen); }, [chosen, onChange]);
  async function pick(role: Role, id: string | null) {
    setError(null);
    try {
      if (role === "core") await api.setPlanningRoute(id); else await api.setAgentsModel(id);
      setChosen(now => ({ ...now, [role]: id }));
    } catch (e) {
      const said = e instanceof Error ? e.message.trim() : "";
      setError(/^not found$/i.test(said) ? "Restart Mavo, then choose again." : said || "Couldn't save that.");
    }
  }
  async function remove(route: ModelRoute) {
    // Removing Mavo Core's model moves Core to another saved model first; with none left, the
    // person is told plainly that Mavo goes back to setup.
    const replacement = chosen.core === route.id ? routes.find(r => r.id !== route.id && r.has_credential) : undefined;
    const lastForCore = chosen.core === route.id && !replacement;
    if (!window.confirm(lastForCore
      ? `Remove ${route.name} and its key? It's Mavo Core's only model, so you'll pick another in setup.`
      : `Remove ${route.name} and its key?`)) return;
    setError(null);
    if (replacement) await pick("core", replacement.id);
    try { await api.deleteRoute(route.id); }
    catch (e) { if (!/not found/i.test(e instanceof Error ? e.message : "")) { setError("Couldn't remove it."); return; } }  // already gone is done
    await reload();
  }
  const usable = routes.filter(r => r.has_credential);
  return <div className="model-roles">
    {(["core", "agents"] as Role[]).map((role, i) => {
      const about = ROLES[role], id = chosen[role];
      const current = usable.find(r => r.id === id);
      const picking = role === "core" || ownForAgents;
      return <motion.section key={role} className="model-role" data-role={role}
        initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * .08, duration: .5, ease: [.16, 1, .3, 1] }}>
        <h2>{about.title}</h2>
        <p className="model-role-what">{about.what}</p>
        {role === "agents" && <label className="model-role-same">
          <input type="checkbox" checked={!ownForAgents} onChange={e => { setOwnForAgents(!e.target.checked); if (e.target.checked && chosen.agents) void pick("agents", null); }} />Same as Mavo Core
        </label>}
        {picking && <div className="model-role-pick">
          {usable.length > 0 && <select className="form-control" aria-label={`Model for ${about.title}`} value={id ?? ""} onChange={e => void pick(role, e.target.value || null)}>
            {/* Mavo Core is never set back to none: once it has a model, there is no blank to pick. */}
            {(role !== "core" || !id) && <option value="">Choose a model</option>}
            {usable.map(r => <option key={r.id} value={r.id}>{r.name !== r.model ? `${r.name} · ${r.model}` : r.model}</option>)}
          </select>}
          {current && <button type="button" className="model-role-remove" aria-label={`Remove ${current.name}`} title="Remove this model" onClick={() => void remove(current)}><X size={14} /></button>}
          {adding !== role && <button type="button" className="onboarding-add" onClick={() => setAdding(role)}><Plus size={14} />{usable.length ? "Add" : "Add a model"}</button>}
        </div>}
        <AnimatePresence>{adding === role && picking && <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }} style={{ overflow: "hidden" }}>
          <RouteForm existing={null} hint={about.hint} onClose={() => setAdding(null)} onSaved={route => void addAndTry(role, route)} />
        </motion.div>}</AnimatePresence>
        {tried[role] && <p className="model-role-tried" data-ok={tried[role]!.ok} role="status">{tried[role]!.busy && <span className="startup-spin-inline" />}{tried[role]!.text}</p>}
        {role === "core" && current && looksLight(current.model) && <p className="model-role-warn" role="note">This looks like a small model. Mavo Core may plan less well with it.</p>}
      </motion.section>;
    })}
    {error && <p role="alert" className="notice error-notice">{error}</p>}
  </div>;
}
