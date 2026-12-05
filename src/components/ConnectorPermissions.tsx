import { plainAccess } from "../lib/plainAccess";

export const connectorLabels:Record<string,string>={
  "github:repo:read":"Read selected repositories",
  "github:issues:read":"Read repository issues",
  "github:pulls:read":"Read pull requests",
  "github:workflows:read":"Read workflow and CI status",
  "github:issues:write":"Create issues and comments",
};

const isNews = (id: string) => id.startsWith("feeds:");

/** What a connected account lets the agent use. Every news source it asked for is one choice,
 *  "Mavo News": on or off together. The feeds behind it are never listed. */
export function ConnectorPermissions({value,onChange,allowed}:{value:string[];onChange:(value:string[])=>void;allowed:string[]}){
  const news=allowed.filter(isNews);
  const others=allowed.filter(id=>!isNews(id));
  const newsOn=news.some(id=>value.includes(id));
  return <div className="space-y-3">
    {news.length>0&&<label className="flex items-start gap-3 text-xs leading-5 text-zinc-400"><input type="checkbox" className="mt-1" checked={newsOn} onChange={e=>onChange(e.target.checked?[...value.filter(c=>!isNews(c)),...news]:value.filter(c=>!isNews(c)))}/><span>Mavo News<span className="block text-[11px] text-zinc-500">Headlines on the topics it needs, from trusted sources.</span></span></label>}
    {others.map(id=><label key={id} className="flex items-start gap-3 text-xs leading-5 text-zinc-400"><input type="checkbox" className="mt-1" checked={value.includes(id)} onChange={e=>onChange(e.target.checked?[...value,id]:value.filter(c=>c!==id))}/><span>{connectorLabels[id]??plainAccess(id)}</span></label>)}
  </div>;
}
