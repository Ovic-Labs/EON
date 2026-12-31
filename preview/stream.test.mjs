import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { Windows } from "./web/stream.js";

test("overlap, skipped windows and missing frames stay bounded", () => {
  const w = new Windows(4);
  const stamps = [];
  function emit(samples, us) {
    stamps.push([Array.from(samples), us]);
    return stamps.length !== 2;
  }
  for (let i = 0; i < 5; i++)
    w.push({ start: i * 4, samples: Float32Array.from([i, i, i, i]) }, emit);
  assert.deepEqual(stamps[1], [[1, 1, 1, 1, 2, 2, 2, 2], 1000000]);
  assert.equal(w.sent, 3);
  assert.equal(w.skipped, 1);
  w.push({ start: 24, samples: new Float32Array(4) }, emit);
  assert.equal(w.missed, 4);
  assert.equal(stamps.length, 4);
  assert.equal(w.buffer.length, 8);
  w.clear();
  assert.equal(w.length, 0);
  assert.equal(w.buffer.some(Boolean), false);
});

test("temporal display requires two contiguous accepted windows and resets on gaps", () => {
  const w = new Windows(16000);
  const fixture = JSON.parse(
    readFileSync("tests/fixtures/ers-response.json"),
  ).body;
  const obs = fixture.estimate.modalities.audio.evidence[0];
  const a = fixture.media.audio.acoustics;
  a.trailing_voice_ms =
    20 *
    a.windows.slice(-50).filter((x) => x.speech_activity && x.rms >= 0.003)
      .length;
  const observe = (us) => {
    obs.timestamp_us = us;
    fixture.id = String(us);
    return w.observe(fixture);
  };
  assert.equal(observe(0).label, null);
  assert.equal(observe(1000000).label, obs.prediction.label_id);
  assert.equal(observe(4000000).label, null);
  fixture.config_sha256 = "configuration-changed";
  assert.equal(observe(5000000).label, null);
  obs.status = "INSUFFICIENT_EVIDENCE";
  assert.equal(observe(6000000).label, null);
  obs.status = "SUCCESS";
  assert.equal(observe(7000000).label, null);
  a.trailing_voice_ms = 0;
  assert.equal(observe(8000000).label, null);
});

test("a skipped hop invalidates pending results and duplicate transfers cannot rewind capture", () => {
  const w = new Windows(4);
  const samples = new Float32Array(4);
  const submit = (start, ok) => w.push({ start, samples }, () => ok);
  submit(0, true);
  submit(4, true);
  const before = w.generation;
  submit(4, true);
  assert.equal(w.sent, 1);
  submit(8, false);
  assert.notEqual(w.generation, before);
  assert.equal(w.skipped, 1);
  assert.equal(w.next, 12);
});
