// Run inside a trusted Node service. Never embed credentials in browser code.
import { EMSClient, type ClientConfig } from "@ovic-labs/eon-ems";

export async function inspect(config: ClientConfig, id: string, signal?: AbortSignal) {
  const client = new EMSClient(config);
  const memory = await client.getMemory(id, signal);
  const related = await client.call("get_memory_associations", {memory_id: id}, signal);
  return {version: memory.version, evidence: memory.evidence, related};
}
