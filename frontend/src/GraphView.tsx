import { useEffect, useRef, useState } from 'react';
import cytoscape, { Core } from 'cytoscape';
import { Download, Maximize, Minus, Plus, Network } from 'lucide-react';
import type {Graph, Node, Edge} from './api';
const palette:Record<string,string>={PERSON:'#a74e64',ORGANIZATION:'#b17d25',CONCEPT:'#17765d',WORK:'#3f7fba',EVENT:'#8b63a5',PRINCIPLE:'#418b90'};
export default function GraphView({data,onSelect,compact=false}:{data:Graph;onSelect?:(kind:'entity'|'relationship',item:Node|Edge)=>void;compact?:boolean}){
  const container=useRef<HTMLDivElement>(null), cy=useRef<Core|null>(null);
  const [count,setCount]=useState(0);
  useEffect(()=>{
    if(!container.current||!data.nodes.length)return;
    const instance=cytoscape({container:container.current,elements:[...data.nodes.map(n=>({data:{...n,label:n.name,color:palette[n.type||'']||'#17765d'}})),...data.edges.map(e=>({data:{...e,label:e.relation}}))],
      style:[{selector:'node',style:{'background-color':'data(color)',label:'data(label)','font-size':compact?10:12,'text-valign':'bottom','text-margin-y':8,'text-wrap':'wrap','text-max-width':'110px',width:compact?20:28,height:compact?20:28,color:'#273a35','border-width':2,'border-color':'#fff'}},
        {selector:'edge',style:{width:1.5,'line-color':'#b9c9c2','target-arrow-color':'#8aa69b','target-arrow-shape':'triangle','curve-style':'bezier',label:compact?'':'data(label)','font-size':8,'text-rotation':'autorotate','text-background-color':'#fff','text-background-opacity':0.9,'text-background-padding':'3px'}},
        {selector:'edge[relation = "RELATES_TO"]',style:{width:1,'line-style':'dashed','line-color':'#d3dcd8','target-arrow-shape':'none',label:''}},
        {selector:':selected',style:{'border-color':'#e1ae38','border-width':4,'line-color':'#d2a22e','target-arrow-color':'#d2a22e'}}],
      layout:{name:'cose',animate:false,padding:compact?25:45,nodeRepulsion:()=>7000,idealEdgeLength:()=>110},minZoom:0.15,maxZoom:3,wheelSensitivity:0.2});
    cy.current=instance;setCount(data.nodes.length);
    instance.on('tap','node',event=>onSelect?.('entity',event.target.data()));
    instance.on('tap','edge',event=>onSelect?.('relationship',event.target.data()));
    const observer=new ResizeObserver(()=>{instance.resize();instance.fit(undefined,30);});observer.observe(container.current);
    return()=>{observer.disconnect();instance.destroy();cy.current=null;};
  },[data,onSelect,compact]);
  return <div className={'graph-surface '+(compact?'compact':'')}>
    <div ref={container} className="graph-canvas" aria-label="Đồ thị tri thức"/>
    {!data.nodes.length&&<div className="graph-empty"><Network size={36}/><span>Chưa có thực thể</span></div>}
    {!!data.nodes.length&&<><div className="graph-counter">{count} thực thể · {data.edges.length} quan hệ</div><div className="graph-tools">
      <button title="Thu nhỏ" onClick={()=>cy.current?.zoom((cy.current?.zoom()||1)/1.25)}><Minus size={16}/></button>
      <button title="Phóng to" onClick={()=>cy.current?.zoom((cy.current?.zoom()||1)*1.25)}><Plus size={16}/></button>
      <button title="Vừa khung" onClick={()=>cy.current?.fit(undefined,35)}><Maximize size={16}/></button>
      <button title="Tải ảnh đồ thị" onClick={()=>{const a=document.createElement('a');a.href=cy.current?.png({bg:'#ffffff',scale:2})||'';a.download='knowledge-graph.png';a.click();}}><Download size={16}/></button>
    </div></>}
  </div>;
}
