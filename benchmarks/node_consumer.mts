import { ERS, type Grid, type FusionResult } from "@ovic-labs/eon-ers";
const client = await ERS.load({device:"cpu"});
const values: Grid[] = [];
await client.batch(values);
const report: FusionResult = await client.analyzeMultimodal([]);
console.log(report.status, client.inferenceReady("audio"));
client.close();
