const {MemoryClient}=require("./dist");
const assert=require("node:assert/strict");
const lines=require("node:readline").createInterface({input:process.stdin});
const input=lines[Symbol.asyncIterator]();
async function read() {return JSON.parse((await input.next()).value);}
async function run(){
  const client=new MemoryClient(async req=>{console.log(JSON.stringify(req));return read()});
  const made=await client.call({op:"process",...await read()});
  assert.equal(made.status,"MEMORY_CREATED_WITH_UNCERTAINTY");
  const id=made.id;
  const found=await client.get(id);
  assert.deepEqual(found.result,(await client.list()).result.memories[0]);
  assert.equal(found.result.evidence.disposition,"UNCERTAIN");
  const update={op:"update",id,expected:1,change:{tag:"wire"}};
  assert.equal((await client.call(update)).result.version,2);
  assert.equal((await client.call(update)).error,"VERSION_CONFLICT");
  assert.equal((await client.call({op:"history",id})).result.length,2);
}
run().then(()=>lines.close(),e=>{console.error(e.code||e.name);process.exit(1)});
