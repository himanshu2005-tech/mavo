// Conversation/sidebar regression fixture. No real Crew, accounts, or model requests.
import { mountWorkspace, attempted } from './workspace-refinement-probe';
import { identityCrew } from './crew-identity-probe';
import { api } from '../src/lib/api';
import { useAppStore } from '../src/store/app';
import type { Conversation, CrewInstance } from '../src/types';

let draft: CrewInstance;
export function mountSetupWorkspace({ batchOnly = false } = {}) {
  mountWorkspace({ history: true });
  const source = identityCrew(1, true);
  draft = { ...source, name: 'Inbox Curator', review_interval_minutes: 1440,
    configuration_plan: { ...source.configuration_plan!, draft: { ...source.configuration_plan!.draft,
      name: 'Inbox Curator', review_interval_minutes: 1440 } } };
  const conversations = useAppStore.getState().conversations.map((c, i): Conversation => i ? c : {
    ...c, planning_crew_ids: [draft.id], planning_crew_id: batchOnly ? null : draft.id,
  });
  api.coreConversations = async () => conversations;
  api.crewDrafts = async () => [draft];
  api.telegram = async () => ({ connected: false } as Awaited<ReturnType<typeof api.telegram>>);
  useAppStore.setState({ setupDrafts: [draft], conversations });
}

export function refineSetup() {
  draft = { ...draft, name: 'Inbox Pulse', review_interval_minutes: 30,
    responsibilities: 'Summarise only new important mail every 30 minutes. Never change or send mail.',
    configuration_plan: { ...draft.configuration_plan!, phase: 'ready', questions: [],
      draft: { ...draft.configuration_plan!.draft, name: 'Inbox Pulse',
        responsibilities: 'Summarise only new important mail every 30 minutes. Never change or send mail.',
        review_interval_minutes: 30, requested_google_resources: ['gmail'],
        requested_google_capabilities: ['gmail:read', 'gmail:body'] } } };
  useAppStore.getState().upsertCrew(draft);
}
export function switchChat(id: string) { useAppStore.setState({ activeConversationId: id }); }
export function removeDraft() { useAppStore.setState({ setupDrafts: [] }); }
export function setupSnapshot() { return { attempted, status: draft.status, crews: useAppStore.getState().crew.length }; }
