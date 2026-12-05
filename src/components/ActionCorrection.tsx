export interface ActionCorrectionDetails {
  reason: string;
  before: Record<string, string>;
  after: Record<string, string>;
  resolved: boolean;
}

/** Safe parameter previews from the backend, never permission-edit controls. */
export function ActionCorrection({ correction }: { correction: ActionCorrectionDetails }) {
  const fields = [...new Set([...Object.keys(correction.before), ...Object.keys(correction.after)])]
    .filter(key => correction.before[key] !== correction.after[key]);
  return <details className="act-correction mt-2 text-xs">
    <summary>Adjusted for this task · {correction.resolved ? 'Applied' : 'Not applied'}</summary>
    <p className="text-zinc-400 mt-2">{correction.reason}</p>
    {fields.length > 0 && <dl className="mt-2 space-y-2">
      {fields.map(field => <div key={field}>
        <dt className="font-medium">{field.replaceAll('_', ' ')}</dt>
        <dd className="text-zinc-400 break-words">
          {correction.before[field] ?? 'Not set'} → {correction.after[field] ?? 'Not set'}
        </dd>
      </div>)}
    </dl>}
    <p className="text-zinc-400 mt-2">Saved action permissions are unchanged.</p>
  </details>;
}
