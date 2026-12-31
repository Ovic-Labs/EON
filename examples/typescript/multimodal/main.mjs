import { ERS, serialize } from "@ovic-labs/eon-ers";
import { readFileSync } from "node:fs";
const sdk = await ERS.load();
try {
  sdk.loadModel(
    readFileSync(
      "tests/models/registry/ers-vision-synthetic/0.1.0/weights.eon",
    ),
    "c0d2927b657ab9e50abeb9d774e4958afc67dae63dab9859e5ed65d91320e0be",
    true,
  );
  const grid = {
    features: new Float64Array(256),
    quality: 1,
    timestamp_us: 100000,
  };
  sdk.loadModel(
    readFileSync("tests/models/registry/ers-audio-synthetic/0.1.0/weights.eon"),
    "19134d33eff1c6ffdaa401047a6619cd9d4f0653484226f990d95f2de5e1479e",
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
