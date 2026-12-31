import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import Ajv from "ajv/dist/2020.js";
import addFormats from "ajv-formats";
import { ERS, ConfigurationError, resolve } from "@ovic-labs/eon-ers";
test("fusion lifecycle and cancellation", async () => {
  const sdk = await ERS.create();
  assert.equal(
    (await sdk.analyzeMultimodal([])).category,
    "INSUFFICIENT_EVIDENCE",
  );
  assert.throws(
    () => sdk.createStreamSession({ frames: 0 }),
    ConfigurationError,
  );
  const s = sdk.createStreamSession();
  await s.stop(true);
  await assert.rejects(s.submit({}), { code: "ERS_007" });
  sdk.close();
  await assert.rejects(sdk.analyzeMultimodal([]), { code: "ERS_007" });
});
const ajv = addFormats(new Ajv());
const validator = (path) =>
  ajv.compile(
    JSON.parse(
      readFileSync(
        new URL("../../../schemas/" + path + ".schema.json", import.meta.url),
      ),
    ),
  );
test("public package and lifecycle", async () => {
  const sdk = await ERS.create();
  assert.equal(sdk.state, "READY");
  assert.throws(() => sdk.recognize(null), { code: "ERS_006" });
  sdk.close();
  sdk.close();
  assert.throws(() => sdk.initialize(), { code: "ERS_007" });
  assert.equal(sdk.state, "STOPPED");
  const manual = new ERS();
  manual.initialize();
  assert.equal(manual.state, "READY");
  manual.close();
});
test("configuration and error schemas", () => {
  const valid = validator("configuration/config");
  const error = validator("errors/error");
  assert.ok(valid(resolve()));
  for (const options of [
    { device: "gpu" },
    { thread_count: true },
    { timeout_ms: 1.5 },
    { unknown: 1 },
    { model_directory: "../private" },
    { retain_inputs: true },
  ]) {
    assert.equal(valid(options), false);
    assert.throws(
      () => resolve(options),
      (e) => e instanceof ConfigurationError && error(e.toJSON()),
    );
  }
});
test("result contract forbids evidence on unavailable results", () => {
  const valid = validator("output/result");
  const example = {
    schema_version: "1.0.0",
    status: "not_implemented",
    prediction: null,
    confidence: null,
    uncertainty: null,
    modalities: [],
    input_quality: null,
    model: null,
    timestamp: null,
    metadata: {},
  };
  assert.ok(valid(example));
  assert.equal(valid({ ...example, confidence: 1 }), false);
});
import { measurePCM } from "@ovic-labs/eon-ers";
test("PCM frame validation and metrics", () => {
  const samples = new Int16Array([-32768, 0, 16384, 32767]);
  const r = measurePCM(samples, 16000, 2);
  assert.ok(validator("processing/pcm")(r));
  assert.equal(r.duration_us, 125);
  assert.equal(r.quality.clipping_ratio, 0.5);
  assert.throws(() => measurePCM(samples, 16000, 3), { code: "ERS_001" });
  assert.throws(
    () => measurePCM(samples, 16000, 2, "test", 0, { max_input_bytes: 2 }),
    { code: "ERS_004" },
  );
});
import { Network } from "@ovic-labs/eon-ers";
const validateRecognition = validator("recognition/result");
for (const kind of ["vision", "audio"]) {
  test(kind + " fixture network", () => {
    const dir = new URL(
      "../../../tests/models/registry/ers-" + kind + "-synthetic/0.1.0/",
      import.meta.url,
    );
    const weights = readFileSync(new URL("weights.eon", dir));
    const { sha256 } = JSON.parse(readFileSync(new URL("manifest.json", dir)));
    assert.throws(() => new Network(weights, sha256), { code: "ERS_005" });
    const net = new Network(weights, sha256, true);
    const x = new Float64Array(256);
    const row = net.predict(x, 1);
    assert.ok(validateRecognition(row));
    assert.notDeepEqual(
      row.metadata.probabilities,
      net.predict(x.fill(0.95), 1).metadata.probabilities,
    );
    assert.throws(() => net.predict(x.fill(NaN), 1), { code: "ERS_001" });
    net.close();
    assert.throws(() => net.predict(x, 1), { code: "ERS_007" });
  });
}
test("prepared SDK and bounded batch", async () => {
  const sdk = await ERS.load();
  const file = readFileSync(
    new URL(
      "../../../tests/models/registry/ers-vision-synthetic/0.1.0/weights.eon",
      import.meta.url,
    ),
  );
  sdk.loadModel(
    file,
    "c0d2927b657ab9e50abeb9d774e4958afc67dae63dab9859e5ed65d91320e0be",
    true,
  );
  const grid = { features: new Float64Array(256), quality: 1, timestamp_us: 3 };
  assert.equal(sdk.analyzeImage(grid).modality, "vision");
  assert.equal(sdk.inferenceReady("video"), true);
  assert.equal(sdk.inferenceReady("audio"), false);
  assert.throws(() => sdk.analyzeImage({ ...grid, timestamp_us: undefined }), {
    code: "ERS_001",
  });
  const stream = sdk.createStreamSession({ capacity: 1 });
  const event = sdk.analyze({ ...grid, modality: "vision" });
  const pending = stream.submit(event);
  assert.equal(stream.queueDepth, 1);
  await assert.rejects(stream.submit(event), { code: "ERS_004" });
  const rejected = assert.rejects(pending, { code: "ERS_004" });
  await stream.stop(true);
  await rejected;
  assert.equal(stream.queueDepth, 0);
  assert.equal(sdk.analyzeVideo([grid]).modalities[2].evidence.length, 1);
  assert.ok(validator("sdk/health")(sdk.health()));
  assert.ok(validator("sdk/model")(sdk.loadedModels()[0]));
  const input = [
    { ...grid, modality: "audio" },
    { ...grid, modality: "vision" },
  ];
  const out = await sdk.batch(input);
  assert.equal(out[0].error, "ERS_005");
  assert.equal(out[1].index, 1);
  await assert.rejects(sdk.batch(input, AbortSignal.abort()), {
    code: "ERS_004",
  });
  sdk.close();
  assert.deepEqual(sdk.health().loaded, []);
});
