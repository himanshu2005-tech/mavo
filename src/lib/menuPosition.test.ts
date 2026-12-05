import { expect, it } from "vitest";
import { menuPosition } from "./menuPosition";

it("opens below a roomy input, or above a low input without leaving the viewport",()=>{
  const below=menuPosition({left:40,top:80,bottom:120,width:300},{width:800,height:600});
  expect(below).toEqual({left:40,width:300,maxHeight:312,top:126});
  const above=menuPosition({left:700,top:550,bottom:590,width:300},{width:800,height:600});
  expect(above).toEqual({left:492,width:300,maxHeight:312,bottom:56});
});
it("bounds wide and narrow suggestions to the available work area",()=>{
  const small=menuPosition({left:0,top:50,bottom:90,width:500},{width:240,height:200});
  expect(small.left).toBe(8);expect(small.width).toBe(224);expect(small.maxHeight).toBeLessThanOrEqual(102);
});
