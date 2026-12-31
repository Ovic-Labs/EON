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

  const session = sdk.createStreamSession();
  try {
    console.log(
      (await session.submit(sdk.analyze({ ...grid, modality: "video" })))
        .status,
    );
  } finally {
    await session.stop();
  }
} finally {
  sdk.close();
}
