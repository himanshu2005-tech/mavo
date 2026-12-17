import { FirstJob, GreetingPreview } from "./SetupLive";
import { SetupFiles } from "./SetupFiles";
import {ArrowLeft,ArrowRight,Check,LoaderCircle} from 'lucide-react';
import {AboutYou,type About} from './AboutYou';
import {WorkplaceChoice} from './WorkplaceChoice';
import {ActionAsks} from './ActionAsks';
import {ThemeSwitch} from './ThemeSwitch';
import {ModelRoles} from './ModelRoles';
import {IntroFilm} from './IntroFilm';
import {AnimatePresence,motion} from 'motion/react';
import {useCallback,useEffect,useRef,useState,type ReactNode} from 'react';
import {api} from '../lib/api';
import {validOnboarding,type OnboardingState} from '../lib/onboarding';
import {PrivacyPolicyLink} from './PrivacyPolicy';
import {ResourcesPage} from '../pages/ResourcesPage';
import {ActionRulesSetup} from '../pages/ActionsPage';
import {MavoMark} from './MavoMark';
import {useAppStore} from '../store/app';

const steps=['providers','connect','act','about'] as const;
const titles={providers:'Choose your models',connect:'Connect your accounts',act:'Action rules',about:'A little about you'};
const labels={providers:'Models',connect:'Connect',act:'Action rules',about:'About you'};
const lines={
  providers:'Mavo needs an AI model to think. Mavo Core is the assistant you talk to. Your agents are helpers that do jobs for you. Use one model for both, or pick two.',
  act:'Every action your agents could take, for what you just connected and for this computer. Turn on what you want new agents to start with. Each agent can still be changed later in Action rules.',
  connect:'Optional: Google, GitHub, Notion, Slack, WhatsApp and more for your agents to use. What you connect here decides which actions you see next. You can do this later in Connections.',
  about:'So Mavo and your agents speak and work the way you like, and know your files. Only your name is needed.',
};

/** First-use setup, saved by Mavo's local service (no account): the two models, optional
 *  connections, then a few questions. Once done the chat and agents open. */
export function OnboardingGate({children}:{children:ReactNode}) {
  const [state,setState]=useState<OnboardingState|null>(null);
  const [error,setError]=useState<string|null>(null);
  const [busy,setBusy]=useState(false);
  const [routesLoaded,setRoutesLoaded]=useState(false);
  const [routeError,setRouteError]=useState<string|null>(null);
  const [about,setAbout]=useState<About>({name:'',role:'',place:'',tone:'',hours:'',language:'',want:''});
  // What each finished step set, shown under it in the rail.
  const [done,setDone]=useState<{providers?:string;connect?:string;act?:string}>({});
  // Where Mavo works: the folder its projects and files go in, chosen here and saved on Finish.
  const [workplace,setWorkplace]=useState('');
  // Finish waits while the memory model is still downloading.
  const [memory,setMemory]=useState<{status:string;progress:number}|null>(null);
  const onMemory=useCallback((m:{status:string;progress:number})=>setMemory({status:m.status,progress:m.progress}),[]);
  const fetching=memory?.status==='downloading';
  const [film,setFilm]=useState(false);
  // After the film, the first job they picked waits in the chat, to send or change.
  const firstAsk=useRef('');
  const endFilm=useCallback(()=>{setFilm(false);const ask=firstAsk.current.trim();if(ask)useAppStore.getState().startInChat(firstAsk.current);},[]);
  // After Start over: anything only the provider can finish (e.g. removing Mavo at Google).
  const [leftover]=useState<string[]>(()=>{try{return JSON.parse(sessionStorage.getItem('mavo-start-over-left')??'[]') as string[];}catch{return [];}});
  const [roles,setRoles]=useState<{core:string|null;agents:string|null}>({core:null,agents:null});
  const storeRoutes=useAppStore(s=>s.routes);
  const active=useRef(true);
  const load=useCallback(async()=>{
    setError(null);
    try {
      const value=await api.onboarding();
      if (!validOnboarding(value)) throw Error('Setup returned an invalid response. Please retry.');
      if (active.current) setState(value);
    } catch (reason) {if(active.current)setError(reason instanceof Error?reason.message:'Could not load setup.');}
  },[]);
  useEffect(()=>{active.current=true;void load();return()=>{active.current=false;};},[load]);
  // Checked again on coming back to Mavo: with something gone (a removed model key), setup shows.
  useEffect(()=>{const again=()=>{void api.onboarding().then(v=>{if(active.current&&validOnboarding(v))setState(v);}).catch(()=>undefined);};window.addEventListener('focus',again);return()=>window.removeEventListener('focus',again);},[]);
  const refreshRoutes=useCallback(async()=>{
    setRoutesLoaded(false);setRouteError(null);
    try {
      const [saved,status]=await Promise.all([api.routes(),api.status()]);
      if(active.current) {
        setRoutesLoaded(true);
        useAppStore.getState().setRoutes(saved);useAppStore.getState().setStatus(status);
      }
    } catch(reason) {if(active.current)setRouteError(reason instanceof Error?reason.message:'Could not load providers.');}
  },[]);
  useEffect(()=>{if(state?.step==='providers')void refreshRoutes();},[state?.step,refreshRoutes]);
  useEffect(()=>{if(state?.about)setAbout(now=>({...now,...state.about}));},[state?.about]);
  useEffect(()=>{
    const step=state?.step;
    if(!step||step==='welcome'||step==='complete'||step==='providers')return;
    let live=true;
    void api.routes().then(list=>{const used=list.find(r=>r.id===roles.core)??list.find(r=>r.has_credential);if(live&&used)setDone(d=>({...d,providers:used.name}));}).catch(()=>undefined);
    if(step!=='connect')void api.connectors().then(list=>{const on=list.filter(c=>c.connected).map(c=>c.name.replace(/ Workspace$/,''));if(live)setDone(d=>({...d,connect:on.length?on.join(', '):'Nothing yet'}));}).catch(()=>undefined);
    if(step==='about')void api.actionPolicies().then(v=>{const on=v.actions.filter(a=>a.rule.enabled).length;if(live)setDone(d=>({...d,act:on?`${on} of ${v.actions.length} actions on`:'Nothing on yet'}));}).catch(()=>undefined);
    return()=>{live=false;};
  },[state?.step,roles.core]);
  // Enter continues, when not typing in a field or pressing a button.
  const canGo=useRef<()=>void>(()=>undefined);
  useEffect(()=>{
    const key=(e:KeyboardEvent)=>{
      if(e.key!=='Enter'||e.shiftKey||e.ctrlKey||e.altKey||e.metaKey||e.isComposing)return;
      const el=e.target as HTMLElement|null;
      if(el?.closest('input,textarea,select,button,a,[contenteditable],[role=radio],[role=switch]'))return;
      e.preventDefault();canGo.current();
    };
    window.addEventListener('keydown',key);return()=>window.removeEventListener('keydown',key);
  },[]);
  async function advance(action:'next'|'back') {
    if(!state||busy)return;
    setBusy(true);setError(null);
    try {
      let revision=state.revision;
      if(state.step==='about'&&action==='next'){
        if(workplace)await api.setWorkplace(workplace);
        revision=(await api.saveAbout(about,revision)).revision;
      }
      const value=await api.advanceOnboarding(action,revision);
      if(!validOnboarding(value))throw Error('Setup returned an invalid response. Reload setup to continue.');
      if(value.step==='complete'){firstAsk.current=about.want??'';setFilm(true);try{sessionStorage.removeItem('mavo-start-over-left');}catch{/* fine */}}
      if(active.current)setState(value);
    } catch(reason){if(active.current)setError(reason instanceof Error?reason.message:'Could not save setup.');}
    finally{if(active.current)setBusy(false);}
  }
  /** Back to a finished step from the rail, one step at a time (setup is saved as it goes). */
  async function jump(target:number) {
    if(!state||busy)return;
    let now=state;const from=steps.indexOf(now.step as typeof steps[number]);
    if(target>=from)return;
    setBusy(true);setError(null);
    try {
      for(let i=from;i>target;i--){
        const value=await api.advanceOnboarding('back',now.revision);
        if(!validOnboarding(value))throw Error('Setup returned an invalid response. Reload setup to continue.');
        now=value;
      }
      if(active.current)setState(now);
    } catch(reason){if(active.current)setError(reason instanceof Error?reason.message:'Could not go back.');}
    finally{if(active.current)setBusy(false);}
  }
  // Setup done: the app, with the short film over it the first time.
  if(state?.step==='complete')return <>{children}<AnimatePresence>{film&&<IntroFilm key="film" onDone={endFilm}/>}</AnimatePresence></>;
  // The very first screen: what Mavo is, in plain words, before any setup. Setup once opened
  // straight on choosing an AI model.
  if(state?.step==='welcome')return <main className="ob-welcome" aria-label="Welcome to Mavo">
    <div className="ob-welcome-top"><ThemeSwitch /></div>
    <section className="ob-welcome-body">
      <MavoMark size={44} label="Mavo"/>
      <h1>Welcome to Mavo</h1>
      <p className="ob-welcome-lead">Your own assistant on this computer. Tell it what you want looked after, and it sets up helpers to do it.</p>
      <ul className="ob-welcome-points">
        <li><b>Talk to Mavo Core</b><span>Ask for anything. It plans the work.</span></li>
        <li><b>Agents do the jobs</b><span>Small helpers that check your mail, news, calendar and more.</span></li>
        <li><b>You stay in charge</b><span>They only use what you allow, and ask before anything big.</span></li>
      </ul>
      <p className="ob-welcome-note">Setup takes about 3 minutes: pick an AI model, connect accounts if you like, and tell Mavo a little about you.</p>
      {error&&<div className="notice error-notice" role="alert">{error}</div>}
      <button className="btn-primary ob-welcome-go" disabled={busy} onClick={()=>void advance('next')}>{busy?<LoaderCircle size={14} className="animate-spin"/>:null}Get started{!busy&&<ArrowRight size={14}/>}</button>
    </section>
    <footer className="ob-welcome-foot"><PrivacyPolicyLink /></footer>
  </main>;
  // Continue needs a model for Mavo Core whose key is saved (a local model needs none).
  const ready=routesLoaded&&!!roles.core&&storeRoutes.some(route=>route.id===roles.core&&route.has_credential);
  const at=state?Math.max(0,steps.indexOf(state.step as typeof steps[number])):0;
  const blocked=busy||fetching||(state?.step==='providers'&&!ready)||(state?.step==='about'&&!about.name.trim());
  canGo.current=()=>{if(state&&!blocked)void advance('next');};
  return <main className="onboarding" aria-label="Set up Mavo">
    <aside className="ob-rail">
      <span className="ob-brand"><MavoMark size={22} label="Mavo"/></span>
      {state&&<ol className="ob-steps" aria-label="Setup progress">
        {steps.map((step,index)=>{
          const summary=index<at?(step==='about'?about.name:done[step as keyof typeof done]):undefined;
          const inner=<>{index===at&&<motion.i layoutId="ob-now" className="ob-now" transition={{type:'spring',stiffness:380,damping:34}}/>}
            <span>{index<at?<Check size={11} strokeWidth={2.5}/>:index+1}</span><b className="ob-step-text">{labels[step]}{summary&&<small>{summary}</small>}</b></>;
          return <li key={step} data-state={index<at?'done':index===at?'now':'next'} aria-current={index===at?'step':undefined}>
            {index<at?<button type="button" className="ob-step-go" disabled={busy} onClick={()=>void jump(index)} title={`Back to ${labels[step]}`}>{inner}</button>:inner}
          </li>;
        })}
      </ol>}
      <div className="ob-rail-foot"><ThemeSwitch /><PrivacyPolicyLink /></div>
    </aside>
    {state&&<span className="ob-numeral" aria-hidden="true" key={`n-${state.step}`}>{String(at+1).padStart(2,'0')}</span>}
    {!state?<section className="ob-stage"><div className="ob-column">
      {error?<><h1>Setup could not load.</h1><p role="alert" className="ob-line">{error}</p><button className="btn-secondary" onClick={()=>void load()}>Try again</button></>
        :<p role="status" className="ob-line"><LoaderCircle size={15} className="animate-spin"/>Getting ready…</p>}
    </div></section>:<>
      <AnimatePresence mode="wait" initial={false}>
      <motion.section className="ob-stage" key={state.step} initial={{opacity:0,y:18}} animate={{opacity:1,y:0}} exit={{opacity:0,y:-10}} transition={{duration:.4,ease:[.16,1,.3,1]}}>
        <div className="ob-column">
          <p className="ob-eyebrow">{`Step ${at+1} of ${steps.length}`}</p>
          <h1>{titles[state.step as keyof typeof titles]}</h1>
          <p className="ob-line">{lines[state.step as keyof typeof lines]}</p>
          {state.step==='providers'&&leftover.length>0&&<ul className="ob-leftover" aria-label="To finish outside Mavo">{leftover.map(line=><li key={line}>{line}</li>)}</ul>}
          {error&&<div className="notice error-notice" role="alert">{error}</div>}
          {state.step==='providers'&&<div className="ob-body">
            {routeError&&<div className="notice error-notice" role="alert">{routeError}<button className="btn-quiet" onClick={()=>void refreshRoutes()}>Retry</button></div>}
            {!routesLoaded&&!routeError&&<p role="status" className="ob-line"><LoaderCircle size={14} className="animate-spin"/>Loading…</p>}
            {routesLoaded&&<ModelRoles onChange={setRoles}/>}
            <p className="ob-note">Your keys stay on this computer, locked by Windows. Mavo sends each new model one short test.</p>
          </div>}
          {state.step==='connect'&&<div className="ob-body"><ResourcesPage setup/></div>}
          {state.step==='act'&&<div className="ob-body ob-body-wide"><ActionRulesSetup/><section className="ob-asks" aria-labelledby="ob-asks-title"><h2 id="ob-asks-title">When agents ask you first</h2><ActionAsks connectedOnly/></section></div>}
          {state.step==='about'&&<div className="ob-body"><GreetingPreview about={about}/><AboutYou value={about} onChange={setAbout} onMemory={onMemory}/>
            <FirstJob value={about.want??''} onChange={want=>setAbout(a=>({...a,want}))}/>
            <section className="ob-workplace" aria-labelledby="ob-workplace-title">
              <h2 id="ob-workplace-title">Where Mavo works</h2>
              <p className="ob-line">The folder where Mavo saves what it makes, like projects, files and reports. Agents only work with files in here.</p>
              <WorkplaceChoice value={workplace} onChange={setWorkplace}/>
            </section>
            <SetupFiles/></div>}
        </div>
      </motion.section>
      </AnimatePresence>
      <footer className="ob-bottom">
        <button className="btn-quiet" disabled={busy} onClick={()=>void advance('back')}><ArrowLeft size={14}/>Back</button>
        <div>{state.step==='providers'&&!ready&&routesLoaded&&<span className="ob-note">Pick a model for Mavo Core to go on.</span>}
          {state.step==='about'&&!about.name.trim()&&<span className="ob-note">Add your name to finish.</span>}
          {state.step==='about'&&fetching?<span className="ob-note ob-wait" role="status"><LoaderCircle size={13} className="animate-spin"/>Getting memory ready… {memory!.progress}%</span>
          :<button className="btn-primary" disabled={blocked} title="Enter" onClick={()=>void advance('next')}>
            {busy?<LoaderCircle size={14} className="animate-spin"/>:null}{state.step==='about'?'Finish':'Continue'}{!busy&&<ArrowRight size={14}/>}</button>}
        </div>
      </footer>
    </>}
  </main>;
}
