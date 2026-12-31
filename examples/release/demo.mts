import {
    ERS,
    ERSError,
    InvalidInputError,
    ResourceError,
    version,
    type Grid,
} from "@ovic-labs/eon-ers";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import assert from "node:assert/strict";

const root = process.argv[2];
if (!root) throw new Error("Provide a registry");
const sdk = await ERS.load({ device: "cpu" });
try {
    for (const [kind, pin] of Object.entries({
        vision: "c0d2927b657ab9e50abeb9d774e4958afc67dae63dab9859e5ed65d91320e0be",
        audio: "19134d33eff1c6ffdaa401047a6619cd9d4f0653484226f990d95f2de5e1479e",
    })) {
        sdk.loadModel(
            readFileSync(
                join(
                    root,
                    "ers-" + kind + "-synthetic",
                    "0.1.0",
                    "weights.eon",
                ),
            ),
            pin,
            true,
        );
    }
    // Generated normalized grids. Capture timestamps use microseconds.
    const frame: Grid = {
        modality: "vision",
        features: Float64Array.from({ length: 256 }, (_, i) => (i % 16) / 16),
        quality: 1,
        timestamp_us: 0,
    };
    assert.throws(
        () => sdk.analyze({ ...frame, quality: -1 }),
        InvalidInputError,
    );
    const vision = sdk.analyze(frame);
    const audio = sdk.analyze({ ...frame, modality: "audio" });
    const video = sdk.analyzeVideo([frame, { ...frame, timestamp_us: 100000 }]);
    assert.equal(video.modalities[2].evidence.length, 2);
    const result = await sdk.analyzeMultimodal([vision, audio]);
    assert.notEqual(result.status, "FAILED");
    console.log(version, process.version, result.status, result.category);
    const stream = sdk.createStreamSession();
    try {
        await stream.submit(vision);
        const cancelled = assert.rejects(stream.submit(audio), ResourceError);
        await stream.stop(true);
        await cancelled;
    } finally {
        await stream.stop(true);
    }
} catch (error) {
    console.error(
        error instanceof ERSError ? error.code : "Check registry and inputs",
    );
    process.exitCode = 1;
} finally {
    sdk.close();
}
