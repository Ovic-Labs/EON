const { EMSClient, EMSAPIError } = require("@ovic-labs/eon-ems");
const assert=require("node:assert/strict");
async function run(){
 const opts={url:process.env.EMS_URL,token:process.env.EMS_TOKEN};
 const c=new EMSClient(opts);
 const key=process.env.EMS_ID;
 assert.equal((await c.health()).storage,"AVAILABLE");
 const m=await c.getMemory(key);
 assert.equal(m.memory_id,key);
 const ids=[];
 for await(const x of c.memories({limit:1}))ids.push(x.memory_id);
 assert(ids.includes(key));
 for(const op of ["get_context","get_memory_associations","get_memory_conflicts"])
    await c.call(op,{memory_id:key});
 for(const op of ["get_detected_patterns","rank_relevant_memories","reconstruct_context","events"])
    await c.call(op,{});
 for(const episode_id of m.episode_ids)await c.call("get_episode",{episode_id});
 await assert.rejects(c.getMemory("invalid"),{code:"EMS_INVALID_REQUEST"});
 await assert.rejects(c.health(AbortSignal.abort()),{code:"EMS_CANCELLED"});
 await assert.rejects(new EMSClient({...opts,token:crypto.randomUUID()}).health(),{code:"EMS_AUTHENTICATION_FAILED"});
 assert(!JSON.stringify(c).includes(opts.token));
 if(process.env.EMS_SHORT)await assert.rejects(new EMSClient({...opts,timeoutMs:1}).health(),{code:"EMS_REQUEST_TIMEOUT"});
 console.log(m.memory_id,m.source_event_id);
}
run().catch(e=>{console.error(e instanceof EMSAPIError?e.code:e.name);process.exitCode=1;});
