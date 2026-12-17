import { create } from "zustand";
import {mergeExecution,type ExecutionFeed,type RuntimeSnapshot} from '../lib/executionSignals';
import type { CrewProposal } from "../types";
import type { AppStatus, Conversation, CrewInstance, CrewTemplate, ModelRoute, NavId } from "../types";

interface AppState {
  chatsLoaded?: boolean;
  chatMentions:Record<string,import('../lib/orchestration').MentionRef[]>;
  execution:ExecutionFeed|null;
  executionError:string|null;
  setExecution:(snapshot:RuntimeSnapshot)=>void;
  setExecutionError:(error:string|null)=>void;
  workspaceEpoch: number;
  chatInputs: Record<string,string>;
  pendingChatMessages: Record<string,string>;
  /** The reply so far, while Mavo is still writing it (per chat). */
  streamingReplies: Record<string,string>;
  chatErrors: Record<string,string>;
  chatFailures: Record<string,{message:string;error:string;requestId:string;problem?:import('../lib/api').CoreProblem}>;
  chatRefinements: Record<string,string>;
  crewProposals: CrewProposal[];
  setCrewProposals: (proposals: CrewProposal[]) => void;
  page: NavId;
  status: AppStatus | null;
  statusError: string | null;
  conversations: Conversation[];
  crew: CrewInstance[];
  setupDrafts: CrewInstance[];
  deletedCrewIds: string[];
  setSetupDrafts: (drafts: CrewInstance[]) => void;
  crewTemplates: CrewTemplate[];
  routes: ModelRoute[];
  activeConversationId: string | null;
  selectedRouteId: string;
  /** Where you are: home (the graph) or one of the sheets over it. "chat" and "crew" are the old
   *  pages' names: both land on home, "chat" with the chat open. */
  setPage: (page: NavId | "chat" | "crew") => void;
  chatOpen: boolean;
  setChatOpen: (open: boolean) => void;
  /** Which side of the chat: your agents and Mavo talking with you, or building agents. */
  chatTab: "chat" | "inbox";
  setChatTab: (tab: "chat" | "inbox" | "build") => void;
  /** An agent the graph should select and show (from a desktop card, a chat card, ...). */
  focusAgent: string | null;
  openAgent: (id: string | null) => void;
  /** A draft to keep shaping in chat. */
  refineRequest: string | null;
  refineInChat: (id: string | null) => void;
  /** Bumped to put the cursor in the chat box. */
  chatFocus: number;
  startInChat: (text: string) => void;
  /** "New agent": the chat box starts with a fixed "Make an agent that", and only the rest is typed. */
  chatAgentMode: boolean;
  startAgentInChat: () => void;
  setStatus: (status: AppStatus) => void;
  setStatusError: (error: string | null) => void;
  setConversations: (conversations: Conversation[]) => void;
  setCrew: (crew: CrewInstance[]) => void;
  setCrewTemplates: (templates: CrewTemplate[]) => void;
  setRoutes: (routes: ModelRoute[]) => void;
  upsertRoute: (route: ModelRoute) => void;
  removeRoute: (id: string) => void;
  upsertCrew: (crew: CrewInstance) => void;
  removeCrew: (id: string) => void;
  setActiveConversation: (id: string | null) => void;
  setSelectedRoute: (id: string) => void;
  upsertConversation: (conversation: Conversation, activate?: boolean) => void;
  removeConversation: (id: string) => void;
}

export function clearWorkspace() {
  useAppStore.setState({chatMentions:{},chatFailures:{}});
  useAppStore.setState(state=>({chatsLoaded:false,execution:null,executionError:null,workspaceEpoch:state.workspaceEpoch+1,chatInputs:{},pendingChatMessages:{},streamingReplies:{},chatErrors:{},chatRefinements:{},conversations: [], crew: [], setupDrafts: [], deletedCrewIds: [], crewProposals: [], routes: [], status: null, statusError: null, activeConversationId: null, selectedRouteId: "", page: "home", focusAgent: null, refineRequest: null}));
}

export const useAppStore = create<AppState>((set) => ({
  chatMentions:{},
  execution:null,executionError:null,
  setExecution:snapshot=>set(state=>({execution:mergeExecution(state.execution,snapshot),executionError:null})),
  setExecutionError:executionError=>set({executionError}),
  workspaceEpoch: 0,
  chatInputs: {},
  pendingChatMessages: {},
  streamingReplies: {},
  chatErrors: {},
  chatFailures: {},
  chatRefinements: {},
  crewProposals: [],
  setCrewProposals: (crewProposals) => set({ crewProposals }),
  page: "home",
  chatOpen: (() => { try { return localStorage.getItem("mavo-chat-open") !== "0"; } catch { return true; } })(),
  setChatOpen: (chatOpen) => { try { localStorage.setItem("mavo-chat-open", chatOpen ? "1" : "0"); } catch { /* fine */ } set({ chatOpen }); },
  chatTab: (() => { try { return localStorage.getItem("mavo-chat-tab") === "inbox" ? "inbox" : "chat"; } catch { return "chat"; } })(),
  setChatTab: (tab) => { const chatTab=tab==='build'?'chat':tab;try { localStorage.setItem("mavo-chat-tab", chatTab); } catch { /* fine */ } set({ chatTab }); },
  focusAgent: null,
  openAgent: (focusAgent) => set({ page: "home", focusAgent }),
  refineRequest: null,
  refineInChat: (refineRequest) => { try { localStorage.setItem("mavo-chat-open", "1"); } catch { /* fine */ } set({ refineRequest, page: "home", chatOpen: true, chatTab: "chat" }); },
  chatFocus: 0,
  startInChat: (text) => { try { localStorage.setItem("mavo-chat-open", "1"); } catch { /* fine */ } set(state => ({ page: "home", chatOpen: true, chatTab: "chat", chatFocus: state.chatFocus + 1, activeConversationId: null, chatAgentMode: false, chatInputs: { ...state.chatInputs, new: text } })); },
  chatAgentMode: false,
  startAgentInChat: () => { try { localStorage.setItem("mavo-chat-open", "1"); } catch { /* fine */ } set(state => ({ page: "home", chatOpen: true, chatTab: "chat", chatFocus: state.chatFocus + 1, activeConversationId: null, chatAgentMode: true, chatInputs: { ...state.chatInputs, new: "" } })); },
  status: null,
  statusError: null,
  conversations: [],
  crew: [],
  setupDrafts: [],
  deletedCrewIds: [],
  setSetupDrafts: (drafts) => set(state=>({setupDrafts: drafts.filter(d=>d.status==="draft"&&!state.deletedCrewIds.includes(d.id)&&!state.crew.some(c=>c.id===d.id))})),
  crewTemplates: [],
  routes: [],
  activeConversationId: null,
  selectedRouteId: "",
  setPage: (page) => {
    if (page === "chat") { try { localStorage.setItem("mavo-chat-open", "1"); } catch { /* fine */ } set(state => ({ page: "home", chatOpen: true, chatFocus: state.chatFocus + 1 })); }
    else set({ page: page === "crew" ? "home" : page });
  },
  setStatus: (status) => set({ status, statusError: null }),
  setStatusError: (statusError) => set({ statusError }),
  // A refreshed list never changes which chat the person is in. A new chat not sent yet (none
  // chosen) stays open, and one the list does not show yet is kept; only the very first list
  // opens the latest chat. A refresh while they typed in a new chat once jumped them to their
  // latest chat (the agent made there), and what they had typed was gone.
  setConversations: (conversations) => set(state=>{
    const active=state.activeConversationId;
    const kept=active&&!conversations.some(c=>c.id===active)?state.conversations.find(c=>c.id===active):undefined;
    const firstLoad=!state.chatsLoaded;
    return {
      conversations: kept?[kept,...conversations]:conversations,
      activeConversationId: firstLoad&&!active ? conversations[0]?.id??null : active,
      chatsLoaded: true,
    };
  }),
  setCrew: (crew) => set(state=>({crew: crew.filter(c=>c.status!=="draft"&&!state.deletedCrewIds.includes(c.id))})),
  setCrewTemplates: (crewTemplates) => set({ crewTemplates }),
  setRoutes: (routes) => set((state) => ({ routes, selectedRouteId: routes.some((route) => route.id === state.selectedRouteId) ? state.selectedRouteId : routes[0]?.id ?? "" })),
  upsertRoute: (route) => set((state) => ({ routes: [route, ...state.routes.filter((item) => item.id !== route.id)], selectedRouteId: state.selectedRouteId || route.id })),
  removeRoute: (id) => set((state) => { const routes = state.routes.filter((item) => item.id !== id); return { routes, selectedRouteId: state.selectedRouteId === id ? routes[0]?.id ?? "" : state.selectedRouteId }; }),
  upsertCrew: (item) => set((state) => state.deletedCrewIds.includes(item.id) ? {} : item.status === "draft"
    ? {setupDrafts: [item, ...state.setupDrafts.filter(d=>d.id!==item.id)], crew:state.crew.filter(c=>c.id!==item.id)}
    : {crew: [item, ...state.crew.filter(c=>c.id!==item.id)], setupDrafts:state.setupDrafts.filter(d=>d.id!==item.id)}),
  removeCrew: (id) => set((state) => ({ crew: state.crew.filter((item) => item.id !== id), setupDrafts:state.setupDrafts.filter(d=>d.id!==id), deletedCrewIds:[...new Set([...state.deletedCrewIds,id])] })),
  setActiveConversation: (activeConversationId) => set({ activeConversationId }),
  setSelectedRoute: (selectedRouteId) => set({ selectedRouteId }),
  removeConversation: (id) => set(state=>{
    const conversations=state.conversations.filter(c=>c.id!==id);
    const without=(values:Record<string,string>)=>Object.fromEntries(Object.entries(values).filter(([key])=>key!==id));
    return {conversations,activeConversationId:state.activeConversationId===id?conversations[0]?.id??null:state.activeConversationId,chatInputs:without(state.chatInputs),pendingChatMessages:without(state.pendingChatMessages),chatErrors:without(state.chatErrors),chatRefinements:without(state.chatRefinements),chatFailures:Object.fromEntries(Object.entries(state.chatFailures).filter(([key])=>key!==id))};
  }),
  upsertConversation: (conversation, activate=true) =>
    set((state) => ({
      conversations: [conversation, ...state.conversations.filter((item) => item.id !== conversation.id)],
      activeConversationId: activate?conversation.id:state.activeConversationId
    }))
}));
