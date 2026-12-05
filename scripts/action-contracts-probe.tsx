// Real catalog component with fail-closed APIs; never part of the desktop entry point.
import { createRoot, type Root } from 'react-dom/client';
import { ToolCatalog } from '../src/components/ToolCatalog';
import { api } from '../src/lib/api';
import { applyTheme } from '../src/lib/theme';
import type { ToolTag } from '../src/types';
import { attempted, mountWorkspace, unmountWorkspace } from './workspace-refinement-probe';

let root: Root | null = null;
export function mountContracts(tags: ToolTag[], theme: 'dark' | 'light') {
  root?.unmount(); root = null;
  mountWorkspace(); unmountWorkspace(); applyTheme(theme);
  api.toolTags = async () => ({ tags });
  let host = document.getElementById('action-contracts-probe');
  if (!host) { host = document.createElement('div'); host.id = 'action-contracts-probe'; document.body.append(host); }
  host.className = 'app-shell';
  host.style.cssText = 'position:fixed;inset:0;z-index:1;overflow:auto;padding:20px;';
  root = createRoot(host);
  root.render(<main style={{ maxWidth: 640, margin: 'auto' }}><h1>Tools & result contracts</h1><ToolCatalog crewId="isolated-fixture" /></main>);
}
export function unexpectedOperations() { return attempted; }
