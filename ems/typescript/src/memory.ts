import { validate, StorageError } from "./index";
import type { Context, Event, Modality } from "./contracts";

export interface CoreMemory {
  memory_id: string;
  memory_schema_version: "1.0.0";
  memory_status: "ACTIVE" | "ARCHIVED";
  version: number;
  evidence: Event;
  observation_category: string;
  source_modality: Modality[];
  importance_score: number | null;
  importance_score_version: string;
  eligibility_policy_version: string;
}
export interface MemoryFilters {
  session_id?: string;
  interaction_id?: string;
  modality?: Modality;
  category?: string;
  status?: CoreMemory["memory_status"];
  start?: string;
  end?: string;
  episode_id?: string;
  limit?: number;
  cursor?: string;
}
export type MemoryCommand =
  | { op: "process"; response_b64: string; context: Context; ers_version: string }
  | { op: "list"; filters: MemoryFilters }
  | { op: "get" | "episode" | "history"; id: string }
  | { op: "update"; id: string; expected: number; change:
      {tag: string} | {memory_status: CoreMemory["memory_status"]} |
      {context_tag: string; context_level: "SESSION" | "INTERACTION"} |
      {kind: "RELATED" | "CONTRADICTS" | "CONTEXT"; target: string} | {unlink:string} };
export interface MemoryReply<T> {
  version: "memory-1";
  id: string|null;
  status: string;
  trace_id: string;
  timestamp: string;
  latency_ms: number;
  result: T|null;
  error: string|null;
}
export type MemoryTransport = (input: MemoryCommand & {version:"memory-1"}) => Promise<unknown>;
function object(x:unknown): x is Record<string,unknown> {
  return !!x && typeof x==="object" && !Array.isArray(x);
}
function validID(x:unknown): x is string {
  return typeof x==="string" && /^[0-9a-f]{32}$/.test(x);
}
function record(x:unknown):x is CoreMemory {
  return object(x) && validID(x.memory_id) && x.memory_schema_version==="1.0.0" &&
    (x.memory_status==="ACTIVE" || x.memory_status==="ARCHIVED") &&
    typeof x.version==="number" && Number.isInteger(x.version) && x.version>0 &&
    validate("Event",x.evidence) && x.evidence.reported_category===x.observation_category &&
    Array.isArray(x.source_modality) && typeof x.importance_score_version==="string" &&
    typeof x.eligibility_policy_version==="string" &&
    (x.importance_score===null || (typeof x.importance_score==="number" && x.importance_score>=0 && x.importance_score<=1));
}
export class MemoryClient {
  constructor(private readonly send:MemoryTransport){}
  async call(input:MemoryCommand):Promise<MemoryReply<unknown>> {
    if ("id" in input && !validID(input.id)) throw new StorageError("INVALID_REQUEST");
    let r:unknown;
    try {r=await this.send({...input,version:"memory-1"});}
    catch {throw new StorageError("STORAGE_UNAVAILABLE");}
    if (!object(r) || r.version!=="memory-1" || !validID(r.trace_id) ||
        (r.id!==null && !validID(r.id)) || typeof r.status!=="string" ||
        typeof r.timestamp!=="string" || typeof r.latency_ms!=="number" ||
        !Number.isFinite(r.latency_ms) || r.latency_ms<0 ||
        (r.error!==null && (typeof r.error!=="string" || !/^[A-Z_]{1,64}$/.test(r.error))))
      throw new StorageError("INVALID_RESPONSE");
    if (!r.error && input.op==="get" && (!record(r.result)||r.result.memory_id!==input.id))
      throw new StorageError("INVALID_RESPONSE");
    if (!r.error && input.op==="list" && (!object(r.result)||!Array.isArray(r.result.memories)||!r.result.memories.every(record)))
      throw new StorageError("INVALID_RESPONSE");
    return r as unknown as MemoryReply<unknown>;
  }
  get(id:string) {return this.call({op:"get",id}) as Promise<MemoryReply<CoreMemory>>;}
  list(filters:MemoryFilters={}) {
    return this.call({op:"list",filters}) as Promise<MemoryReply<{memories:CoreMemory[];next_cursor:string|null}>>;
  }
}
