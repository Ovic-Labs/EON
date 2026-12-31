const {IntelligenceClient}=require("./dist");
const assert=require("node:assert/strict");
const lines=require("node:readline").createInterface({input:process.stdin});
const input=lines[Symbol.asyncIterator]();
async function run(){
 const client=new IntelligenceClient(async req=>{
   console.log(JSON.stringify(req));
   return JSON.parse((await input.next()).value);
 });
 const ranked=await client.rank({limit:2,offset:0});
 assert.equal(ranked.length,2);
 const [source,target]=ranked.map(x=>x.memory_id);
 const created=await client.call("create_memory_association",{source,target});
 assert.equal(created.result.status,"CANDIDATE");
 const updated=await client.updateAssociation(created.result.id,1,"ACTIVE");
 assert.equal(updated.result.version,2);
 const stale=await client.updateAssociation(created.result.id,1,"INVALIDATED");
 assert.equal(stale.error,"VERSION_CONFLICT");
 const page=await client.call("reconstruct_context",{});
 assert.equal(page.result.records.length,3);
}
run().then(()=>lines.close(),err=>{console.error(err.code||err.name);process.exit(1)});
