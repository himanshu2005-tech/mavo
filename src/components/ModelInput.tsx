import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type InputHTMLAttributes } from "react";
import { createPortal } from "react-dom";
import { menuPosition } from "../lib/menuPosition";

type Props = Omit<InputHTMLAttributes<HTMLInputElement>,"value"|"onChange"|"list"> & {
  value:string; options:readonly string[]; onValueChange:(value:string)=>void;
};

/** Editable model ID, not an enum: provider suggestions never prohibit a custom model. */
export function ModelInput({value,options,onValueChange,id,...props}:Props) {
  const generated=useId(), inputId=id??`model-${generated}`, listId=`${inputId}-options`;
  const [open,setOpen]=useState(false),[active,setActive]=useState(-1);
  const [position,setPosition]=useState<ReturnType<typeof menuPosition>|null>(null);
  const wrapper=useRef<HTMLSpanElement>(null),field=useRef<HTMLInputElement>(null),list=useRef<HTMLDivElement>(null);
  const matches=useMemo(()=>[...new Set(options)].filter(option=>option.toLocaleLowerCase().includes(value.toLocaleLowerCase())).slice(0,100),[options,value]);
  useEffect(()=>setActive(-1),[value,options]);
  const expanded=open && !props.disabled && !props.readOnly && options.length>0;
  useLayoutEffect(()=>{
    if(!expanded)return;
    const update=()=>{
      const rect=field.current?.getBoundingClientRect();
      if(!rect)return;
      if(rect.bottom<0||rect.top>window.innerHeight){setOpen(false);return;}
      const next=menuPosition(rect,{width:window.innerWidth,height:window.innerHeight});
      setPosition(previous=>JSON.stringify(previous)===JSON.stringify(next)?previous:next);
    };
    const outside=(event:PointerEvent)=>{if(!wrapper.current?.contains(event.target as Node)&&!list.current?.contains(event.target as Node))setOpen(false);};
    update();
    const observer=new ResizeObserver(update);if(field.current)observer.observe(field.current);
    window.addEventListener("resize",update);window.addEventListener("scroll",update,true);document.addEventListener("pointerdown",outside,true);document.addEventListener("animationend",update,true);document.addEventListener("transitionend",update,true);
    return()=>{observer.disconnect();window.removeEventListener("resize",update);window.removeEventListener("scroll",update,true);document.removeEventListener("pointerdown",outside,true);document.removeEventListener("animationend",update,true);document.removeEventListener("transitionend",update,true);};
  },[expanded]);
  useEffect(()=>{if(expanded&&active>=0)list.current?.querySelector<HTMLElement>(`[data-index="${active}"]`)?.scrollIntoView({block:"nearest"});},[expanded,active]);
  function choose(next:string){onValueChange(next);setOpen(false);setActive(-1);field.current?.focus();}
  return <span ref={wrapper} className="mavo-model-input">
    <input {...props} ref={field} id={inputId} value={value} role="combobox" aria-autocomplete="list" aria-expanded={expanded} aria-controls={expanded?listId:undefined}
      aria-activedescendant={expanded&&active>=0&&matches[active]?`${listId}-${active}`:undefined} autoComplete="off"
      onChange={event=>{onValueChange(event.target.value);setOpen(true);}}
      onFocus={event=>{setOpen(true);props.onFocus?.(event);}}
      onClick={event=>{setOpen(true);props.onClick?.(event);}}
      onBlur={event=>{if(!list.current?.contains(event.relatedTarget))setOpen(false);props.onBlur?.(event);}}
      onKeyDown={event=>{
        props.onKeyDown?.(event);if(event.defaultPrevented||props.readOnly)return;
        if(event.key==="Escape"&&expanded){event.preventDefault();event.stopPropagation();setOpen(false);setActive(-1);}
        else if((event.key==="ArrowDown"||event.key==="ArrowUp")&&options.length){event.preventDefault();setOpen(true);setActive(index=>matches.length?(index+(event.key==="ArrowDown"?1:index<0?0:-1)+matches.length)%matches.length:-1);}
        else if(event.key==="Enter"&&expanded&&active>=0&&matches[active]){event.preventDefault();choose(matches[active]);}
        else if(event.key==="Tab"||event.key==="Enter")setOpen(false);
      }} />
    {options.length>0&&<button type="button" className="mavo-model-toggle" aria-label="Choose a model" aria-expanded={expanded} disabled={props.disabled||props.readOnly} onPointerDown={event=>event.preventDefault()} onClick={()=>{if(expanded)setOpen(false);else{field.current?.focus();setOpen(true);}}}>Models</button>}
    {expanded&&position&&createPortal(<div ref={list} className="mavo-options" id={listId} role="listbox" aria-label="Model suggestions" style={position}>
      {matches.map((option,index)=><button key={option} type="button" role="option" id={`${listId}-${index}`} data-index={index} aria-selected={option===value} data-active={index===active||undefined} className="mavo-option" tabIndex={-1} onPointerDown={event=>event.preventDefault()} onClick={()=>choose(option)}><span>{option}</span></button>)}
      {!matches.length&&<p className="mavo-options-note">No matching suggestions. You can enter any model ID.</p>}
      {matches.length===100&&<p className="mavo-options-note">Type to narrow the suggestions.</p>}
    </div>,document.body)}
  </span>;
}
