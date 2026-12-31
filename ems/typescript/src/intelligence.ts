import { StorageError } from "./storage";

export type IntelligenceOperation =
  | "compare_memory_timestamps" | "get_temporal_relationship"
  | "reconstruct_event_sequence" | "get_memories_by_time_window"
  | "analyze_temporal_patterns" | "compare_memory_context"
  | "get_contextual_associations" | "calculate_context_relevance" | "reconstruct_context"
  | "find_association_candidates" | "create_memory_association" | "get_memory_associations"
  | "update_association_status" | "detect_observation_patterns" | "get_detected_patterns"
  | "get_pattern_evidence" | "recalculate_pattern" | "rank_relevant_memories"
  | "explain_memory_ranking" | "detect_memory_conflicts" | "get_memory_conflicts"
  | "resolve_memory_conflict" | "calculate_memory_relevance" | "evaluate_memory_decay"
  | "find_consolidation_candidates" | "get_consolidation_history" | "history";
export type AssociationState="CANDIDATE"|"ACTIVE"|"REJECTED"|"SUPERSEDED"|"INVALIDATED";
export interface RankingOptions {
  at?:string; limit?:number; offset?:number; memory_id?:string; session_id?:string;
  episode_id?:string; association_id?:string; pattern_id?:string; query_category?:string;
  criteria?:Record<string,string>; active_only?:boolean;
}
export interface RankedMemory {
  memory_id:string; source_event_id:string; position:number; score:number|null;
  occurred:string; uncertainty:string; qualifications:string[];
  contributions:Record<string,number|null>; algorithm_version:"intelligence-1";
}
type Params=Record<string,unknown>;
export interface IntelligenceRequest {
  version:"intelligence-1"; op:IntelligenceOperation; params:Params;
}
export interface IntelligenceReply {
  version:"intelligence-1"; trace_id:string; timestamp:string; status:string;
  result:Params|null; error:string|null; latency_ms:number;
}
function obj(value:unknown):value is Params {
  return !!value && typeof value==="object" && !Array.isArray(value);
}
function id(x:unknown) {return typeof x==="string" && /^[a-f0-9]{32}$/.test(x);}
function valid(x:unknown):x is RankedMemory {
  return obj(x) && id(x.memory_id) && id(x.source_event_id) && x.algorithm_version==="intelligence-1" &&
    typeof x.position==="number" && Number.isInteger(x.position) && x.position>=1 &&
    typeof x.occurred==="string" && x.occurred.endsWith("Z") &&
    typeof x.uncertainty==="string" && Array.isArray(x.qualifications) && obj(x.contributions) &&
    (x.score===null || (typeof x.score==="number" && x.score>=0 && x.score<=1));
}
export class IntelligenceClient {
  constructor(private readonly transport:(input:IntelligenceRequest)=>Promise<unknown>){}
  async call(op:IntelligenceOperation,params:Params={}):Promise<IntelligenceReply> {
    let r:unknown;
    try {r=await this.transport({version:"intelligence-1",op,params});}
    catch {throw new StorageError("STORAGE_UNAVAILABLE");}
    if (!obj(r) || r.version!=="intelligence-1" || !id(r.trace_id) ||
        typeof r.timestamp!=="string" || !r.timestamp.endsWith("Z") ||
        typeof r.status!=="string" || typeof r.latency_ms!=="number" || !Number.isFinite(r.latency_ms) ||
        r.latency_ms<0 || (r.status==="OK" ? (r.error!==null || !obj(r.result)) :
        (typeof r.error!=="string" || !/^[A-Z_]+$/.test(r.error) || r.result!==null)))
      throw new StorageError("INVALID_RESPONSE");
    if (op==="rank_relevant_memories" && r.status==="OK" &&
        (!obj(r.result)||!Array.isArray(r.result.items)||!r.result.items.every(valid)))
      throw new StorageError("INVALID_RESPONSE");
    return r as unknown as IntelligenceReply;
  }
  async rank(options:RankingOptions={}):Promise<RankedMemory[]> {
    const r=await this.call("rank_relevant_memories",{...options});
    if (r.error) throw new StorageError(r.error);
    return r.result!.items as RankedMemory[];
  }
  updateAssociation(association_id:string,expected:number,status:AssociationState) {
    return this.call("update_association_status",{association_id,expected,status});
  }
}
