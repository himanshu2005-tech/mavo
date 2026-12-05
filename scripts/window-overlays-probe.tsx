// Isolated window/display checks. Every account/action/provider entry is a fixture.
import { useState } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { mountRoom } from './chat-room-probe';
import { unmountWorkspace, attempted } from './workspace-refinement-probe';
import { identityCrew } from './crew-identity-probe';
import { api } from '../src/lib/api';
import { useAppStore } from '../src/store/app';
import { applyTheme } from '../src/lib/theme';
import { DeleteCrewDialog } from '../src/components/DeleteCrewDialog';
import { ChatDialog } from '../src/components/ChatHistory';
import { NaturalCrewBuilder } from '../src/components/NaturalCrewBuilder';
import { PrivacyPolicyLink } from '../src/components/PrivacyPolicy';
import { WorkflowFlow } from '../src/components/WorkflowFlow';
import { MotionProvider } from '../src/components/MotionProvider';

let root: Root | null = null;
let rejectDelete: (() => void) | null = null;
let fakeDeletes = 0;
const flow = [{ id: 'mail', kind: 'read' as const, source: 'gmail', title: 'Read authorized mail' }, { id: 'think', kind: 'think' as const, uses: ['mail'], title: 'Prepare a summary' }];
function readStubs() {
  api.telegram = async () => ({ connected: false, linked: false, alerts: false } as Awaited<ReturnType<typeof api.telegram>>);
  api.connectors = async () => [];
  api.resourceAccess = async () => ({ weather: false, location: false } as Awaited<ReturnType<typeof api.resourceAccess>>);
  api.recipe = async () => ({ enabled: true, recipe: { steps: flow, final: 'think' }, line: '', problem: null } as Awaited<ReturnType<typeof api.recipe>>);
}
export function mountRoomWindows(theme: 'dark' | 'light') {
  root?.unmount(); root = null; document.getElementById('windows-probe')?.remove();
  mountRoom({ widthTheme: theme }); readStubs();
}
function FilteredPanel() {
  const [opened, setOpened] = useState<'delete' | 'rename' | 'chat-delete' | 'builder' | null>(null);
  const close = () => setOpened(null);
  const crew = identityCrew(1);
  const chat = { id: 'window-chat', title: 'A long title ' + 'unbroken'.repeat(40), messages: [], created_at: new Date().toISOString(), updated_at: new Date().toISOString() };
  return <main style={{ height: '100%', padding: 16 }}>
    <button className="btn-secondary" id="outside-control">Background control</button>
    <aside aria-label="Filtered test drawer" style={{ position: 'absolute', right: 8, top: 8, bottom: 8, width: 'min(320px,calc(100% - 16px))', padding: 16, overflow: 'auto', backdropFilter: 'blur(18px)', transform: 'translateZ(0)', background: 'var(--surface)' }}>
      <h1>Window fixtures</h1>
      <div style={{ display: 'grid', gap: 12, marginTop: 24 }}>
        {(['delete','rename','chat-delete','builder'] as const).map(kind => <button key={kind} type="button" className="btn-secondary" onClick={() => setOpened(kind)}>Open {kind}</button>)}
        <PrivacyPolicyLink /><WorkflowFlow steps={flow} />
      </div>
      {opened === 'delete' && <DeleteCrewDialog crew={crew} onClose={close} />}
      {(opened === 'rename' || opened === 'chat-delete') && <ChatDialog mode={opened === 'rename' ? 'rename' : 'delete'} chat={chat} title={chat.title} busy={false} error={null} onTitle={() => undefined} onCancel={close} onConfirm={() => { throw Error('No mutation permitted by this fixture.'); }} />}
      {opened === 'builder' && <NaturalCrewBuilder existingId="team-1" onClose={close} onManual={() => undefined} onCreated={() => undefined} />}
    </aside>
  </main>;
}
export function mountFilteredWindows(theme: 'dark' | 'light') {
  root?.unmount(); root = null;
  mountRoom({ widthTheme: theme }); unmountWorkspace(); readStubs(); applyTheme(theme);
  fakeDeletes = 0; rejectDelete = null;
  api.deleteCrew = async () => { fakeDeletes++; await new Promise<void>((_, reject) => { rejectDelete = () => reject(Error('Synthetic deletion failure; nothing was removed.')); }); };
  const draft = identityCrew(1, true);
  useAppStore.setState({ crew: [], setupDrafts: [draft] });
  let host = document.getElementById('windows-probe');
  if (!host) { host = document.createElement('div'); host.id = 'windows-probe'; document.body.append(host); }
  host.className = 'app-shell'; host.style.cssText = 'position:fixed;inset:0;z-index:1;';
  root = createRoot(host); root.render(<MotionProvider><FilteredPanel /></MotionProvider>);
}
export function rejectFixtureDeletion() { rejectDelete?.(); }
export function windowStats() { return { attempted, fakeDeletes }; }
