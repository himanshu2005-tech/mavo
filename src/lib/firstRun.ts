export interface FirstRunResult {
  status: 'running' | 'passed' | 'partial' | 'failed' | 'interrupted' | 'skipped';
  message: string;
  /** The steps it took in its test: the routine it starts each real run from. */
  routine?: string[];
  /** While it runs: its steps, which is going, and the latest thing it said it is doing. */
  live?: { steps: { title: string; status: string }[]; now: string; second: boolean; at: string };
  started_at?: string;
  /** Which test is running or ran: "quick" or "thorough" (one that only reads), or a workflow's
   *  "quick", "standard" or "thorough". */
  level?: 'quick' | 'standard' | 'thorough';
  /** How long the test may take before it stops by itself. */
  limit_seconds?: number;
  /** A browsing agent's test: it explores the site on its own, up to its limit (3 minutes). */
  explore?: boolean;
  /** It could not find its way on the site: offer to show it once (Let me drive). */
  teach?: boolean;
  /** A thorough test's second run: whether it would alert again, and with the same words. */
  repeat?: { alert: string; quiet: boolean; repeated: boolean };
  measured_calls?: number;
  configured_calls?: number;
  recommended_calls?: number;
  kind?: string;
  cycle_calls?: number;
  preview?: string;
  adapter_id?:string;
  generation?:number;
  confirmed?:boolean;
  proposed_actions?:{operation:string;label?:string;arguments:Record<string,unknown>;checks?:string[];not_verified?:string[]}[];
  unexercised_actions?:string[];
  previewed_action_count?:number;
  resource_checks?:Record<string,{resource:string;item_count:number;supplied_item_count?:number;message_bodies_read?:number}[]>;
  /** "sample" when the person's own data gave it nothing to do, and Mavo tested it with a
   *  sample it wrote: the sample, and a line saying so. */
  tested_with?:'sample';
  phase?:string;
  sample?:Record<string,Record<string,unknown>[]>;
  sample_note?:string;
  /** A workflow's scenarios (kind "workflow"): each, and what it did wrong. */
  done?:number;
  passed_count?:number;
  accepted_with?:string[];
  total?:number;
  round?:number;
  rounds?:number;
  tests?:{name:string;passed:boolean;problems:string[];email?:string;expected?:string[];did?:string[];stopped?:string[]}[];
}

export function firstRunResult(plan: unknown): FirstRunResult | undefined {
  if (!plan || typeof plan !== 'object' || !('first_run' in plan)) return;
  const value = plan.first_run;
  if (!value || typeof value !== 'object' || !('status' in value)) return;
  return value as FirstRunResult;
}

export function firstRunLabel(result?: FirstRunResult): string {
  if (!result) return 'Test it';
  if (result.status === 'running' && result.phase === 'fixing') return `Fixing what failed, round ${result.round ?? 1} of ${result.rounds ?? 2}…`;
  if (result.status === 'running') return result.total ? `${result.round ? 'Testing again' : 'Testing'}… ${result.done ?? 0} of ${result.total}` : 'Testing…';
  if (result.status !== 'passed') return 'Test again';
  return 'Turn it on';
}

/** The test's outcome in a few words. A failure keeps its reason: that is what to fix. */
export function firstRunLine(result?: FirstRunResult): string | null {
  if (!result) return null;
  if (result.status === 'running' && result.phase === 'fixing') return `Fixing what failed, round ${result.round ?? 1} of ${result.rounds ?? 2}…`;
  if (result.status === 'running') return result.total ? `${result.round ? 'Testing again' : 'Testing'}… ${result.done ?? 0} of ${result.total}` : 'Testing…';
  if (result.status === 'interrupted') return 'The test stopped. Test it again.';
  if (result.status === 'skipped') return 'Turned on without a test.';
  // A path's verdict, in plain words: all passed, most passed, or not recommended yet.
  if (result.kind === 'workflow') return result.message || null;
  if (result.status === 'failed') return null;
  if (result.kind === 'action_preview') return null;
  if (result.kind === 'workflow') return result.message || 'Test passed.';
  return 'Test passed.';
}

const TEST_GATES=new Set(['Complete first-run verification before adding this Crew','Review setup and select Verify & add','Review the test preview before enabling changes']);
export function setupBlockers(missing?:string[]):string[]{return (missing??[]).filter(item=>!TEST_GATES.has(item));}

/** What a setup card is rebuilt for: a real change to the agent's setup, never the progress of
 *  its test. Keyed by the whole setup, the card was thrown away and rebuilt every second while
 *  it tested (its animations replayed, its text typed itself again). Only the test's outcome
 *  (status, kind) counts from the test. */
export function setupCardKey(crew: { id: string; configuration_plan?: unknown }): string {
  const plan = { ...((crew.configuration_plan ?? {}) as Record<string, unknown>) };
  const run = plan.first_run as { status?: string; kind?: string } | undefined;
  plan.first_run = run ? { status: run.status, kind: run.kind } : undefined;
  return crew.id + JSON.stringify(plan);
}

/** The test mode, as the person chose it on the card. */
export function levelName(result?: Pick<FirstRunResult, 'level' | 'kind'>): string | null {
  if (!result?.level) return null;
  if (result.kind === 'workflow') return { quick: 'Quick', standard: 'Standard', thorough: 'Thorough' }[result.level];
  return result.level === 'thorough' ? 'Thorough' : 'Quick check';
}
