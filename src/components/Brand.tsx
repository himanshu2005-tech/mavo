import { MavoMark } from './MavoMark';

export function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <div className="brand" aria-label="Mavo" data-compact={compact || undefined}>
      <MavoMark size={compact ? 22 : 28}/>
    </div>
  );
}
