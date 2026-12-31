import {readFileSync} from "node:fs";
import {ERS,Network} from "@ovic-labs/eon-ers";
import assert from "node:assert/strict";
const [v,vpin,a,apin,strategy]=process.argv.slice(2);
const nets=[new Network(readFileSync(v),vpin,true),new Network(readFileSync(a),apin,true)];
const sdk=await ERS.create()
const stream=sdk.createStreamSession({strategy})
const inputs=[]
for(const line of readFileSync(0,"utf8").trim().split("\n")){
 const [k,q,t,...x]=line.split(" ").map(Number)
 const event={kind:["vision","audio","video"][k],result:nets[k===1?1:0].predict(new Float64Array(x),q,t)}
 inputs.push(event)
 await stream.submit(event)
}
const invalid=await sdk.analyzeMultimodal([{...inputs[0],privateData:"redact"}])
assert.equal(invalid.status,"FAILED")
assert.ok(!JSON.stringify(invalid).includes("redact"))
await stream.stop()
const output=await sdk.analyzeMultimodal(inputs,{strategy})
const s=sdk.createStreamSession({capacity:1})
const first=s.submit(inputs[0])
const second=s.submit(inputs[0])
const stopped=s.stop(true)
await assert.rejects(second,{code:"ERS_004"})
await assert.rejects(first,{code:"ERS_004"})
await stopped
sdk.close()
console.log(JSON.stringify(output))
