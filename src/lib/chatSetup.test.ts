import { expect, it } from "vitest";
import type { CrewInstance } from "../types";
import { chatSetupCrews } from "./chatSetup";

const a={id:"a",name:"Inbox Curator",status:"draft"} as CrewInstance;
const b={id:"b",name:"Day Planner",status:"draft"} as CrewInstance;

it("shows a single array-bound draft even when the legacy primary ID is absent",()=>{
  expect(chatSetupCrews([a,b],{planning_crew_ids:["a"]})).toEqual([a]);
});
it("supports legacy and batch bindings without duplicate or deleted cards",()=>{
  expect(chatSetupCrews([a,b],{planning_crew_id:"a"})).toEqual([a]);
  expect(chatSetupCrews([a,b],{planning_crew_ids:["a","b","gone"],planning_crew_id:"a"})).toEqual([a,b]);
});
it("keeps explicit refinement isolated and displays the latest configuration",()=>{
  const edited={...a,name:"Inbox Pulse",review_interval_minutes:30};
  expect(chatSetupCrews([edited,b],{planning_crew_id:"b"},"a")).toEqual([edited]);
  expect(chatSetupCrews([a,b],undefined)).toEqual([]);
  expect(chatSetupCrews([a,b],{planning_crew_id:"b"},"gone")).toEqual([]);
});
