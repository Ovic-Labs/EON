import { ERS, serialize } from "@ovic-labs/eon-ers";
import { readFileSync } from "node:fs";
const sdk = await ERS.load();
try {
  sdk.loadModel(
    readFileSync(
      "tests/models/registry/ers-vision-synthetic/0.1.0/weights.eon",
    ),
    "ff4d93723e592826dc54e8f8291fe39ee4a052a5b8403cc0617f7aa0ced1982e",
    true,
  );
  const grid = {
    features: new Float64Array(256),
    quality: 1,
    timestamp_us: 100000,
  };
  sdk.loadModel(
    readFileSync("tests/models/registry/ers-audio-synthetic/0.1.0/weights.eon"),
    "f3bcea263647cb00a3ba3b291d5e25180a4ef5ed6d96d54757b82357d86dbdf4",
    true,
  );
  console.log(
    serialize(
      await sdk.analyzeMultimodal([
        sdk.analyze({ ...grid, modality: "vision" }),
        sdk.analyze({ ...grid, modality: "audio" }),
      ]),
    ),
  );
} finally {
  sdk.close();
}
