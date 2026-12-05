import { useEffect, useState } from 'react';
import { api } from '../lib/api';
import type { ConversationActivity } from '../lib/orchestration';
import { useAppStore } from '../store/app';
import { ActivityCard } from './ConversationActivity';

/** The desktop uses the same typed, authenticated permission flow as Crew chat. */
export function PermissionRequestCard({ id, onResolved }: { id: string; onResolved: () => void }) {
  const [item, setItem] = useState<ConversationActivity | null>(null);
  const [error, setError] = useState<string | null>(null);
  const epoch = useAppStore(s => s.workspaceEpoch);
  useEffect(() => {
    let live = true;
    setItem(null); setError(null);
    void api.activityEvent(id).then(next => {
      if (live) setItem(next);
    }).catch(e => { if (live) setError(e instanceof Error ? e.message : 'Access request unavailable.'); });
    return () => { live = false; };
  }, [id, epoch]);
  if (error) return <p role="alert">{error}</p>;
  if (!item) return <p role="status">Loading access request…</p>;
  if (item.kind !== 'permission_request' || item.status !== 'pending') return <p role="status">This access request is no longer pending.</p>;
  return <ActivityCard item={item} onChange={onResolved} />;
}
