import Ajv from "ajv/dist/2020";
import formats from "ajv-formats";
import { registry, type Inputs, type Operation } from "./operations";
import type { Event } from "./contracts";
export type { Inputs, Operation };
export interface ClientConfig { url: string; token: string; timeoutMs?: number }
export interface Memory {
  memory_id: string; source_event_id: string; evidence: Event; version: number;
  observation_category: string; memory_status: "ACTIVE" | "ARCHIVED";
}
export interface Notification {
  event_id: string; event_type: string; timestamp: string; memory_ids: string[];
  identity: string; correlation_id: string; source_engine: "EMS"; reference: string;
}
export interface Outputs {
  get_memory: Memory;
  list_memories: { memories: Memory[]; next_cursor: string | null };
  events: { items: Notification[]; next_cursor: string | null; more: boolean };
  create_memory: {status:string; memory_id?:string|null; decision:string; storage:string};
  identity: {identity:string; role:string; operations:Operation[]};
  health: {storage:"AVAILABLE"; schema:string};
  rank_relevant_memories: {items:import("./intelligence").RankedMemory[]; next_offset:number|null; total:number};
}
type Result<K extends Operation> = K extends keyof Outputs ? Outputs[K] : Record<string,unknown>;
export class EMSAPIError extends Error {
  constructor(readonly code:string, readonly requestId="", readonly status=0) {super(code);}
}
const ajv=formats(new Ajv({strict:false,ownProperties:true}));
const checks=new Map<object,ReturnType<typeof ajv.compile>>();
function check(schema:object, value:unknown):boolean {
  let fn=checks.get(schema);
  if (!fn) {
    fn=ajv.compile({$defs:registry.defs,...schema});
    checks.set(schema,fn);
  }
  return !!fn(value);
}
export class EMSClient {
  readonly #token:string;
  readonly #url:string;
  readonly #timeout:number;
  constructor(options:ClientConfig) {
    const match=/^https?:\/\/127\.0\.0\.1:([1-9][0-9]{0,4})$/.exec(options.url);
    this.#timeout=options.timeoutMs??10000;
    if (!match || Number(match[1])>65535 || typeof options.token!=="string" ||
        !/^[A-Za-z0-9_-]{32,128}$/.test(options.token) || !Number.isInteger(this.#timeout) ||
        this.#timeout<1 || this.#timeout>60000) throw new EMSAPIError("EMS_CONFIGURATION_ERROR");
    this.#url=options.url;
    this.#token=options.token;
  }
  async call<K extends Operation>(op:K,params:Inputs[K],signal?:AbortSignal):Promise<Result<K>> {
    if (!Object.hasOwn(registry.routes,op)) throw new EMSAPIError("EMS_INVALID_REQUEST");
    const spec=registry.routes[op];
    if (!check(spec.request,params)) throw new EMSAPIError("EMS_INVALID_REQUEST");
    const key=crypto.randomUUID().replaceAll("-","");
    const timer=AbortSignal.timeout(this.#timeout);
    const stop=signal?AbortSignal.any([signal,timer]):timer;
    try {
      const response=await fetch(this.#url+"/api/v1/ems/"+op,{
        method:spec.get?"GET":"POST",signal:stop,redirect:"error",credentials:"omit",
        headers:{"Content-Type":"application/json","X-EMS-Schema":"1.0.0","X-Request-ID":key,Authorization:"Bearer "+this.#token},
        body:spec.get?undefined:JSON.stringify(params)
      });
      const n=Number(response.headers.get("content-length"));
      if (!(n>0 && n<=16777216)) {await response.body?.cancel(); throw new EMSAPIError("EMS_INVALID_RESPONSE",key);}
      const reply=await response.json();
      if (!check(registry.reply,reply) || reply.success!==response.ok)
        throw new EMSAPIError("EMS_INVALID_RESPONSE",key);
      if (!response.ok) throw new EMSAPIError(reply.error,reply.request_id,response.status);
      if (reply.request_id!==key || !check(spec.response,reply.data))
        throw new EMSAPIError("EMS_INVALID_RESPONSE",key);
      return reply.data;
    } catch(e) {
      if (e instanceof EMSAPIError) throw e;
      throw new EMSAPIError(signal?.aborted?"EMS_CANCELLED":timer.aborted?"EMS_REQUEST_TIMEOUT":
        e instanceof SyntaxError?"EMS_INVALID_RESPONSE":"EMS_SERVICE_UNAVAILABLE",key);
    }
  }
  health(signal?:AbortSignal){return this.call("health",{},signal);}
  getMemory(memory_id:string,signal?:AbortSignal){return this.call("get_memory",{memory_id},signal);}
  async *memories(options:Inputs["list_memories"]={},signal?:AbortSignal):AsyncGenerator<Memory> {
    let cursor=options.cursor;
    do {
      const page=await this.call("list_memories",{...options,cursor},signal);
      yield* page.memories;
      cursor=page.next_cursor??undefined;
    } while(cursor);
  }
}
