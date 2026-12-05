export type SetupStep='welcome'|'providers'|'connect'|'act'|'about'|'complete';
export interface OnboardingState {
  version:2;step:SetupStep;revision:number;completed_at:string|null;
  /** The setup's questions, answered: their name, what they do, how to speak to them. */
  about?:import('../components/AboutYou').About;
  /** What Mavo still needs before the chat: 'providers' (a Mavo Core model), 'about' (their name). */
  missing?:string[];
}

/** Fail closed on absent/malformed progress; never silently bypass first-use setup. */
export function validOnboarding(value:unknown):value is OnboardingState {
  if (!value||typeof value!=='object') return false;
  const state=value as OnboardingState;
  return state.version===2&&['welcome','providers','connect','act','about','complete'].includes(state.step)
    &&Number.isInteger(state.revision)&&state.revision>=0
    &&(state.completed_at===null||typeof state.completed_at==='string')
    &&(state.step!=='complete'||(typeof state.completed_at==='string'&&Number.isFinite(Date.parse(state.completed_at))));
}
