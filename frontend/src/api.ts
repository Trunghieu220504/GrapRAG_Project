export type Node = {id:string;name:string;type?:string;description?:string;quote?:string};
export type Edge = {id:string;source:string;target:string;relation:string;quote?:string};
export type Graph = {nodes:Node[];edges:Edge[];truncated?:boolean;total_nodes?:number;total_edges?:number};
export type Citation = {number:number;chunk_id:string;document_id:string;document_name:string;page:number|null;text:string;graph:Graph;source_graph?:Graph};
export type Answer = {answer:string;citations:Citation[];warnings:string[];mode:string;strategy?:string;sub_questions?:string[];graph:Graph};
export type Message = {id:string;role:string;content:string;payload:Answer|null};
export type Job = {id:string;document_id:string;status:string;stage:string;done:number;total:number;error:string|null};
export type Doc = {id:string;name:string;ext:string;chunks:number;processed:number;parsed_pages?:number;parse_complete?:boolean;warnings?:{page:number;code:string;message:string}[];scope?:{start_page:number;end_page:number|null;ocr:boolean}};
export async function api<T>(path:string, options:RequestInit={}):Promise<T> {
  const response=await fetch('/api'+path,{...options,headers:{...(options.body instanceof FormData?{}:{'Content-Type':'application/json'}),...options.headers}});
  if(!response.ok){const error=await response.json().catch(()=>({detail:response.statusText}));throw new Error(typeof error.detail==='string'?error.detail:JSON.stringify(error.detail));}
  return response.json();
}
export type Stale={communities:boolean;vectors:boolean};
export type Readiness={chunks:number;extracted:number;vector_ready:boolean;communities:number;pending_extraction:number;entities:number;relationships:number;stale?:Stale;busy?:boolean};
export type Labeled={label:string;count:number};
export type SourceMetrics={questions:number;mrr:number|null;hit1:number|null;hit3:number|null;hit6:number|null};
export type RunSummary={hit1:number|null;hit3:number|null;hit6:number|null;mrr:number|null;non_isolated_ratio:number|null;largest_component_ratio:number|null;link_recall:number|null;entity_recall:number|null;quote_verbatim_ratio:number|null;noise_ratio:number|null;keyword_recall:number|null;cites_gold_ratio:number|null;correct_abstention_ratio:number|null;nodes:number;edges:number};
export type RunItem={id:string;created:string;label:string;summary:RunSummary;questions_total:number;stale?:Stale};
export type EvalState={status:'running'|'completed'|'failed';stage:string;done:number;total:number;error:string|null;run?:string};
export type QuestionRow={id:string;question:string;type:string;strategy:string;ranks:Record<string,number|null>;retrieved_pages:(number|null)[];gold_pages:number[]};
export type Report=RunItem&{dataset:string;vector_ready:boolean;
 graph:Record<string,any>&{size_histogram:Labeled[];entity_types:Labeled[];relation_types:Labeled[]};
 gold:{entity_recall:number|null;link_recall:number|null;typed_link_recall:number|null;links_total:number;missing_entities:string[];links:{a:string;b:string;found:boolean;connected:boolean;connected_typed:boolean}[]};
 retrieval:{covered_questions:number;skipped_questions:string[];by_source:Record<string,SourceMetrics>;by_type:Record<string,SourceMetrics>;by_strategy:Record<string,SourceMetrics>;latency_ms:{p50:number|null;p95:number|null};detail:QuestionRow[]};
 answers?:Record<string,any>};
