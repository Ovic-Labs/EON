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
