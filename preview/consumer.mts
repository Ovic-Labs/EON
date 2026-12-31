// Node 24 consumer, run on bounded local test data from consumer_check.py.
import {readFileSync} from "node:fs";
const body = readFileSync(0);
if (!body.length || body.length > 16*1024*1024) throw Error("Input size");
const id = process.argv[2];
const r = await fetch("http://127.0.0.1:8765/api/infer", {
  method:"POST", redirect:"error", signal:AbortSignal.timeout(38000),
  headers:{"Origin":"http://127.0.0.1:8765","Content-Type":"application/octet-stream","X-ERS":"preview-v1",
    "X-Request-ID":id,"X-Parts":JSON.stringify({vision:body.length})},body
});
if (!r.ok || r.headers.get("X-Request-ID") !== id) throw Error("Response mismatch "+r.status);
type ResponseEnvelope = {id:string, mode:string, estimate:{status:string}};
const data = await r.json() as ResponseEnvelope;
if(data.id!==id || data.mode!=="EXPERIMENTAL_CUES") throw Error("Wrong mode");
process.stdout.write(JSON.stringify(data));
