const test = require("node:test");
const assert = require("node:assert/strict");
const { validate, checked } = require("./dist");
const { readFileSync } = require("node:fs");
const read = (file) => JSON.parse(readFileSync(file, "utf8"));
const config = read("../examples/config.json");
test("configuration is closed and versioned", () => {
    assert.equal(checked("Config", config), config);
    for (const patch of [
        { engine: "ERS" },
        { raw_media: true },
        { schema_version: "2" },
        { secret: "hidden" },
        { retention_seconds: 1 },
    ]) {
        assert.throws(() => checked("Config", { ...config, ...patch }), {
            code: "EMS_CONFIGURATION_ERROR",
        });
    }
});
test("reference replay crosses the JS wire boundary", () => {
    const r = read("../../build/ems/replay.json");
    assert.equal(validate("Result", r), true);
    assert.equal(validate("Event", r.event), true);
    assert.equal(validate("Event", { ...r.event, media: "forbidden" }), false);
    assert.equal(validate("Result", { ...r, outcome: "PREPARED" }), false);
    assert.equal(
        validate("Event", { ...r.event, schema_version: "2.0.0" }),
        false,
    );
    assert.equal(validate("Event", { ...r.event, observations: [] }), false);
});
test("C++ and JS agree on typed records", () => {
    for (const [name, value] of Object.entries(
        read("../../build/ems/native.json"),
    )) {
        assert.equal(validate(name, value), true, name);
    }
});

require("node:test")("storage rejects malformed pages, errors and identifiers",async()=>{
  const {StorageClient}=require("./dist");
  const check=require("node:assert/strict");
  const client=new StorageClient(async()=>({version:"1",result:{events:[{}],next_cursor:null}}));
  await check.rejects(client.list(),{code:"INVALID_RESPONSE"});
  await check.rejects(client.get("bad"),{code:"INVALID_REQUEST"});
  await check.rejects(client.list(0),{code:"INVALID_REQUEST"});
  await check.rejects(new StorageClient(async()=>{throw Error()}).list(),{code:"STORAGE_UNAVAILABLE"});
});

require("node:test")("core memory rejects a partial record", async()=>{
  const {MemoryClient}=require("./dist");
  const check=require("node:assert/strict");
  const client=new MemoryClient(async()=>({version:"memory-1",id:null,status:"OK",error:null,trace_id:"a".repeat(32),timestamp:new Date().toISOString(),latency_ms:1,result:{memories:[{}]}}));
  await check.rejects(client.list(),{code:"INVALID_RESPONSE"});
});

require("node:test")("intelligence rejects malformed rank envelopes",async()=>{
 const {IntelligenceClient}=require("./dist");
 const client=new IntelligenceClient(async()=>({version:"intelligence-1",status:"OK",result:{items:[{}]}}));
 await require("node:assert/strict").rejects(client.rank(),{code:"INVALID_RESPONSE"});
});
