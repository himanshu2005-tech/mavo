// Isolated reply controls; no agents, tools or real API/model calls.
import { useState } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { QuestionAnswer } from '../src/components/AlertAnswer';
import { TaskAnswer } from '../src/components/TaskAnswer';
import { api, ApiError } from '../src/lib/api';
import type { TaskRun } from '../src/types';
import { mountWorkspace, unmountWorkspace, attempted } from './workspace-refinement-probe';
import { applyTheme } from '../src/lib/theme';

let root: Root | null = null;
let taskOffline = true;
let taskReply: 'held' | 'success' = 'held';
let reminderReply: 'stale' | 'held' | 'success' = 'stale';
let settleTask: ((success: boolean) => void) | null = null;
const reminderWaits = new Map<string, () => void>();
let change: (id: string) => void = () => undefined;
let requests: unknown[] = [], acknowledgements: string[] = [];
function Harness() {
  const [id, setId] = useState('q1'); change = setId;
  return <main style={{ maxWidth: 760, margin: 'auto', padding: 20, display: 'grid', gap: 24 }}>
    <section className="surface p-4" aria-label="Crew question"><h1>Choose a departure time · {id}</h1><QuestionAnswer id={id} choices={['Morning','Evening']} onAnswered={() => acknowledgements.push(id)} /></section>
    {['date','duration'].map(step => <section key={step} className="surface p-4" aria-label={`Task ${step}`}><h2>{step === 'date' ? 'Which travel date?' : 'How long is the trip?'}</h2><TaskAnswer runId="test-run" stepId={step} onAnswered={() => acknowledgements.push(step)} /></section>)}
  </main>;
}
export function mountQuestions(theme: 'dark' | 'light' = 'dark') {
  root?.unmount(); root = null; mountWorkspace(); unmountWorkspace(); applyTheme(theme);
  taskOffline = true; taskReply = 'held'; reminderReply = 'stale'; requests = []; acknowledgements = []; settleTask = null; reminderWaits.clear();
  api.task = async () => {
    if (taskOffline) throw new ApiError('Temporary offline connection. Your question is still saved.', 0);
    return { id: 'test-run', status: 'needs_you', steps: [{ id: 'date', title: 'Travel date', ask: 'Which date?', choices: [] }, { id: 'duration', title: 'Trip duration', ask: 'How long?', choices: ['One day','Two days'] }] } as TaskRun;
  };
  api.answerTask = async (run, text, step) => {
    requests.push({ kind: 'task', run, step, text });
    if (taskReply === 'held') await new Promise<void>((resolve, reject) => { settleTask = success => success ? resolve() : reject(new ApiError('Temporary reply failure. Retry with the same answer.', 0)); });
    return {} as TaskRun;
  };
  api.answerReminder = async (id, text) => {
    requests.push({ kind: 'reminder', id, text });
    if (reminderReply === 'stale') throw new ApiError('This question belongs to an earlier Crew run', 409);
    if (reminderReply === 'held') await new Promise<void>(resolve => reminderWaits.set(id, resolve));
  };
  let host = document.getElementById('questions-probe');
  if (!host) { host = document.createElement('div'); host.id = 'questions-probe'; document.body.append(host); }
  host.className = 'app-shell'; host.style.cssText = 'position:fixed;inset:0;z-index:1;overflow:auto;';
  root = createRoot(host); root.render(<Harness />);
}
export function reconnectTask() { taskOffline = false; }
export function failTaskReply() { settleTask?.(false); }
export function allowTaskReply() { taskReply = 'success'; }
export function holdReminder() { reminderReply = 'held'; }
export function allowReminder() { reminderReply = 'success'; }
export function resolveReminder(id: string) { reminderWaits.get(id)?.(); }
export function changeQuestion(id: string) { change(id); }
export function questionStats() { return { requests, acknowledgements, attempted }; }
