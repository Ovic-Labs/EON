const {StorageClient} = require("./dist");
const assert = require("node:assert/strict");
const lines = require("node:readline").createInterface({input:process.stdin});
const input = lines[Symbol.asyncIterator]();
async function read(){return JSON.parse((await input.next()).value);}
async function run(){
  const d=await read();
  const client=new StorageClient(async request=>{
    console.log(JSON.stringify(request));
    return read();
  });
  const send=()=>client.ingest(d.response_b64,d.context,d.ers_version);
  const rec=await send();
  assert.equal(rec.status,"STORED");
  assert.equal((await send()).status,"DUPLICATE");
  const page=await client.list(2);
  assert.deepEqual(await client.get(rec.event_id),page.events[0]);
  const id=await client.requestDeletion(rec.event_id);
  assert.equal(await client.deletion(id),"REQUESTED");
  await assert.rejects(client.get(rec.event_id),{code:"NOT_FOUND"});
  assert.equal(await client.deletion(id,true),"COMPLETED");
  assert.equal((await client.list(2)).events.length,0);
}
run().then(()=>lines.close(),e=>{console.error(e.code || e.name);process.exit(1)});
