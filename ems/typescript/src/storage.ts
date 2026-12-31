import type { Context, Event, Disposition } from "./contracts";
import { validate } from "./index";

export interface Page { events: Event[]; next_cursor: string | null }
export interface Receipt {
  status: "STORED" | "DUPLICATE";
  event_id: string;
  memory_id: string | null;
  disposition: Disposition;
}
const states = ["REQUESTED","SCHEDULED","EXECUTING","COMPLETED","FAILED"] as const;
export type DeletionStatus = typeof states[number];
export type Request =
  | {version:"1"; op:"ingest"; response_b64:string; context:Context; ers_version:string}
  | {version:"1"; op:"list"; limit:number; start:string|null; end:string|null; cursor:string|null}
  | {version:"1"; op:"get"|"delete"|"execute"|"status"; id:string};
export type Transport = (request:Request)=>Promise<unknown>;
export class StorageError extends Error {
  constructor(readonly code:string) {super(code)}
}
function check(ok:unknown,code="INVALID_RESPONSE"): asserts ok {
  if (!ok) throw new StorageError(code);
}
function object(x:unknown):x is Record<string,unknown> {
  return !!x && typeof x==="object" && !Array.isArray(x);
}
function id(value:unknown):value is string {
  return typeof value==="string" && /^[0-9a-f]{32}$/.test(value);
}
function cursor(value:unknown) {
  return value===null || (typeof value==="string" && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z\|[a-f0-9]{32}$/.test(value));
}
export class StorageClient {
  constructor(private readonly transport:Transport){}
  private async call(req:Request):Promise<unknown> {
    if ("id" in req) check(id(req.id),"INVALID_REQUEST");
    let r:unknown;
    try { r=await this.transport(req); }
    catch { throw new StorageError("STORAGE_UNAVAILABLE"); }
    check(object(r) && r.version==="1" && Object.keys(r).length===2);
    if ("error" in r) {
      check(typeof r.error==="string" && /^[A-Z_]{1,64}$/.test(r.error));
      throw new StorageError(r.error);
    }
    check("result" in r);
    return r.result;
  }
  async ingest(response_b64:string,context:Context,ers_version:string):Promise<Receipt> {
    check(validate("Context",context) && !!ers_version && response_b64.length>0 && response_b64.length<=5592408,"INVALID_REQUEST");
    const r=await this.call({version:"1",op:"ingest",response_b64,context,ers_version});
    check(object(r) && (r.status==="STORED"||r.status==="DUPLICATE") && id(r.event_id) &&
      (r.memory_id===null||id(r.memory_id)) && typeof r.disposition==="string" &&
      ["OBSERVED","UNCERTAIN","ABSTAINED","MODEL_UNAVAILABLE","MODALITY_UNAVAILABLE","INSUFFICIENT_EVIDENCE","PROCESSING_ERROR"].includes(r.disposition));
    return r as unknown as Receipt;
  }
  async list(limit=25,after:string|null=null,start:string|null=null,end:string|null=null):Promise<Page> {
    check(Number.isInteger(limit) && limit>=1 && limit<=100 && cursor(after),"INVALID_REQUEST");
    const r=await this.call({version:"1",op:"list",limit,cursor:after,start,end});
    check(object(r) && Array.isArray(r.events) && r.events.length<=limit &&
          r.events.every(e=>validate("Event",e)) && cursor(r.next_cursor));
    return r as unknown as Page;
  }
  async get(key:string):Promise<Event> {
    const e=await this.call({version:"1",op:"get",id:key});
    check(validate("Event",e) && e.event_id===key);
    return e;
  }
  async requestDeletion(key:string):Promise<string> {
    const r=await this.call({version:"1",op:"delete",id:key});
    check(id(r));
    return r;
  }
  async deletion(key:string,execute=false):Promise<DeletionStatus> {
    const r=await this.call({version:"1",op:execute?"execute":"status",id:key});
    check(states.some(s=>s===r));
    return r as DeletionStatus;
  }
}
