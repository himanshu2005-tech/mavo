/** How an agent made in three stages works, in plain words: Mavo gathers, its agents think,
 *  Mavo does it (backend three_stage.py). */
export function ThreeStages({ reads, news, acts }: { reads: string[]; news: boolean; acts: string[] }) {
  const gathered = [...reads, ...(news ? ["Mavo News"] : [])];
  const stages = [
    { title: "Gather", by: "Mavo", text: gathered.length ? `Reads ${list(gathered)} once, as clean data. No AI.` : "Collects what the job needs, as clean data. No AI." },
    { title: "Think", by: "Its agents", text: acts.length ? "A planner decides what to do. A checker reviews every change, and the planner fixes it if asked." : "A planner works out what you should know." },
    { title: "Do", by: "Mavo", text: acts.length ? `${list(acts)}, each checked first (busy times, who it writes to) and asked about before its first 3. You see each one as it happens.` : "Tells you on your desktop (and Telegram, if linked). You see it as it happens." },
  ];
  return <ol className="three-stages">
    {stages.map((s, i) => <li key={s.title}>
      <span className="ts-n" aria-hidden="true">{i + 1}</span>
      <div><b>{s.title}</b><small>{s.by}</small><p>{s.text}</p></div>
    </li>)}
  </ol>;
}

function list(items: string[]): string {
  const shown = items.slice(0, 4);
  if (shown.length < 2) return shown.join("");
  return shown.slice(0, -1).join(", ") + " and " + shown[shown.length - 1] + (items.length > 4 ? " and more" : "");
}
