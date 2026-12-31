import { ERS, serialize } from "@ovic-labs/eon-ers";
import { readFileSync } from "node:fs";
const sdk = await ERS.load();
try {
  console.log(JSON.stringify(sdk.health()));
} finally {
  sdk.close();
}
