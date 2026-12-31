import {ERS,serialize} from "@ovic-labs/eon-ers";
import {readFileSync} from "node:fs";
const sdk=await ERS.load();
console.log(JSON.stringify(sdk.health()));
sdk.loadModel(readFileSync(process.argv[2]),process.argv[3],true);
const grid={features:new Float64Array(256),quality:1,timestamp_us:1};
console.log(serialize(await sdk.analyzeMultimodal([sdk.analyze({...grid,modality:"vision"})])));
sdk.close();
