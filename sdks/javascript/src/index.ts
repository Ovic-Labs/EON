export const version = "0.6.1";
export const schemaVersion = "1.0.0";
export const states = [
  "UNINITIALIZED",
  "INITIALIZING",
  "READY",
  "RUNNING",
  "STOPPING",
  "STOPPED",
  "FAILED",
] as const;
export type State = (typeof states)[number];
const levels = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] as const;
export interface ERSConfig {
  device: string;
  processing_mode: string;
  model_id: string;
  model_directory: string;
  log_level: (typeof levels)[number];
  thread_count: number;
  memory_limit_mb: number;
  timeout_ms: number;
  max_input_bytes: number;
  retain_inputs: boolean;
  api_enabled: boolean;
}
const defaults: ERSConfig = {
  device: "cpu",
  processing_mode: "sync",
  model_id: "",
  model_directory: "",
  log_level: "WARNING",
  thread_count: 1,
  memory_limit_mb: 512,
  timeout_ms: 30000,
  max_input_bytes: 16777216,
  retain_inputs: false,
  api_enabled: false,
};
const ranges: Record<string, [number, number]> = {
  thread_count: [1, 256],
  memory_limit_mb: [64, 65536],
  timeout_ms: [1, 600000],
  max_input_bytes: [1, 67108864],
};
export class ERSError extends Error {
  constructor(
    readonly code: string,
    category: string,
    message: string,
  ) {
    super(message);
    this.name = category;
  }
  toJSON() {
    return {
      schema_version: schemaVersion,
      category: this.name,
      code: this.code,
      message: this.message,
    };
  }
}
export class InvalidInputError extends ERSError {
  constructor(message: string) {
    super("ERS_001", "InvalidInputError", message);
  }
}
export class ConfigurationError extends ERSError {
  constructor(message: string) {
    super("ERS_002", "ConfigurationError", message);
  }
}
export class InitializationError extends ERSError {
  constructor(message: string) {
    super("ERS_003", "InitializationError", message);
  }
}
export class ResourceError extends ERSError {
  constructor(message: string) {
    super("ERS_004", "ResourceError", message);
  }
}
export class ModelUnavailableError extends ERSError {
  constructor(message: string) {
    super("ERS_005", "ModelUnavailableError", message);
  }
}
export class UnsupportedOperationError extends ERSError {
  constructor(message: string) {
    super("ERS_006", "UnsupportedOperationError", message);
  }
}
export class RuntimeError extends ERSError {
  constructor(message: string) {
    super("ERS_007", "RuntimeError", message);
  }
}
export class InternalError extends ERSError {
  constructor(message: string) {
    super("ERS_008", "InternalError", message);
  }
}

export function resolve(options: Partial<ERSConfig> = {}): Readonly<ERSConfig> {
  const invalid = () =>
    new ConfigurationError(
      "Check settings against the v1 configuration schema",
    );
  if (
    !options ||
    typeof options !== "object" ||
    ![Object.prototype, null].includes(Object.getPrototypeOf(options)) ||
    Reflect.ownKeys(options).some((key) => !Object.hasOwn(defaults, key))
  )
    throw invalid();
  const cfg = { ...defaults };
  const profile = process.env.ERS_PROFILE ?? "default";
  if (profile === "development") cfg.log_level = "DEBUG";
  else if (profile === "testing") {
    cfg.log_level = "ERROR";
    cfg.timeout_ms = 1000;
  } else if (profile !== "default") throw invalid();
  for (const key of Object.keys(cfg) as (keyof ERSConfig)[]) {
    const raw = process.env["ERS_" + key.toUpperCase()];
    if (Object.hasOwn(options, key))
      Object.assign(cfg, { [key]: options[key] });
    else if (raw !== undefined) {
      const parsed =
        ranges[key] && /^[1-9][0-9]{0,8}$/.test(raw)
          ? Number(raw)
          : typeof cfg[key] === "boolean" && raw === "false"
            ? false
            : raw;
      Object.assign(cfg, { [key]: parsed });
    }
    const v = cfg[key];
    if (typeof v !== typeof defaults[key]) throw invalid();
    if (typeof v === "number") {
      const [lo, hi] = ranges[key];
      if (!Number.isInteger(v) || v < lo || v > hi) throw invalid();
    }
  }
  if (
    cfg.device !== "cpu" ||
    cfg.processing_mode !== "sync" ||
    cfg.retain_inputs ||
    cfg.api_enabled ||
    !levels.includes(cfg.log_level) ||
    !/^[A-Za-z0-9_-]{0,64}$/.test(cfg.model_id) ||
    cfg.model_directory.length > 240 ||
    (cfg.model_directory !== "" &&
      cfg.model_directory
        .split("/")
        .some((part) => !/^[A-Za-z0-9_-]+$/.test(part)))
  )
    throw invalid();
  return Object.freeze(cfg);
}

import {
  fuse,
  FusionStream,
  type FusionOptions,
  type Observation,
} from "./fusion.js";
export * from "./fusion.js";
export interface Grid {
  modality: Observation["kind"];
  features: Float64Array;
  quality: number;
  timestamp_us: number;
}
export class ERS {
  #models = new Map<string, Network>();
  static async load(options: Partial<ERSConfig> = {}) {
    return ERS.create(options);
  }
  #ready() {
    if (this.state !== "READY") throw new RuntimeError("Runtime inactive");
  }
  health() {
    return {
      schema_version: schemaVersion,
      sdk_version: version,
      state: this.state,
      backend: "cpu",
      prepared: true,
      media: false,
      streaming: true,
      loaded: [...this.#models.keys()].sort(),
      production_qualified: false,
    };
  }
  inferenceReady(kind: Grid["modality"]) {
    return (
      this.state === "READY" &&
      this.#models.has(kind === "video" ? "vision" : kind)
    );
  }
  loadedModels() {
    this.#ready();
    return [...this.#models.values()].map((n) => ({
      ...n.metadata,
      schema_version: schemaVersion,
      stage: "TRAINED",
      available: true,
      compatible: true,
    }));
  }
  loadModel(bytes: Uint8Array, pin: string, experimental = false) {
    this.#ready();
    const net = new Network(bytes, pin, experimental);
    const k = net.metadata.modality;
    this.#models.get(k)?.close();
    this.#models.set(k, net);
    return net.metadata;
  }
  unloadModel(k: "audio" | "vision") {
    this.#ready();
    if (!["audio", "vision"].includes(k))
      throw new InvalidInputError("Check modality");
    this.#models.get(k)?.close();
    this.#models.delete(k);
  }
  analyze(g: Grid): Observation {
    this.#ready();
    if (
      !g ||
      !["vision", "audio", "video"].includes(g.modality) ||
      !Number.isSafeInteger(g.timestamp_us) ||
      !(g.features instanceof Float64Array)
    )
      throw new InvalidInputError("Expected prepared grid");
    if (g.features.byteLength > this.config.max_input_bytes)
      throw new ResourceError("Input too large");
    const net = this.#models.get(g.modality === "audio" ? "audio" : "vision");
    if (!net) throw new ModelUnavailableError("Load a pinned model first");
    return {
      kind: g.modality,
      result: net.predict(g.features, g.quality, g.timestamp_us),
    };
  }
  analyzeImage(g: Omit<Grid, "modality">) {
    return this.analyze({ ...g, modality: "vision" }).result;
  }
  analyzeAudio(g: Omit<Grid, "modality">) {
    return this.analyze({ ...g, modality: "audio" }).result;
  }
  analyzeVideo(frames: Omit<Grid, "modality">[], options: FusionOptions = {}) {
    if (
      !Array.isArray(frames) ||
      frames.length < 1 ||
      frames.length > 1024 ||
      frames.length > (options.frames ?? 64)
    )
      throw new InvalidInputError("Check frame count");
    return fuse(
      frames.map((g) => this.analyze({ ...g, modality: "video" })),
      options,
    );
  }
  async batch(
    inputs: Grid[],
    signal?: AbortSignal,
    progress?: (count: number) => void,
  ) {
    this.#ready();
    if (!Array.isArray(inputs) || inputs.length > 256)
      throw new ResourceError("Split batch");
    const out: (
      { index: number; value: Observation } | { index: number; error: string }
    )[] = [];
    const deadline = performance.now() + this.config.timeout_ms;
    for (const g of inputs) {
      await new Promise<void>((resolve) => setImmediate(resolve));
      if (signal?.aborted || performance.now() >= deadline)
        throw new ResourceError("Batch interrupted");
      try {
        out.push({ index: out.length, value: this.analyze(g) });
      } catch (e) {
        if (!(e instanceof ERSError)) throw e;
        out.push({ index: out.length, error: e.code });
      }
      progress?.(out.length);
    }
    return out;
  }
  async analyzeMultimodal(input: Observation[], options: FusionOptions = {}) {
    if (this.state !== "READY") throw new RuntimeError("Runtime inactive");
    return fuse(input, options);
  }
  createStreamSession(options: FusionOptions = {}) {
    if (this.state !== "READY") throw new RuntimeError("Runtime inactive");
    return new FusionStream({ timeout_ms: this.config.timeout_ms, ...options });
  }
  #state: State = "UNINITIALIZED";
  readonly #config: Readonly<ERSConfig>;
  constructor(options: Partial<ERSConfig> = {}) {
    this.#config = resolve(options);
  }
  static async create(options: Partial<ERSConfig> = {}) {
    const instance = new ERS(options);
    instance.initialize();
    return instance;
  }
  get state() {
    return this.#state;
  }
  get config() {
    return this.#config;
  }
  #transition(state: State, level: "INFO" | "DEBUG" = "INFO") {
    this.#state = state;
    if (levels.indexOf(level) >= levels.indexOf(this.config.log_level))
      console.error(
        JSON.stringify({ level, event: "lifecycle", state, device: "cpu" }),
      );
  }
  initialize() {
    if (this.state !== "UNINITIALIZED")
      throw new RuntimeError("Initialize a fresh instance");
    this.#transition("INITIALIZING", "DEBUG");
    this.#transition("READY");
  }
  close() {
    for (const n of this.#models.values()) n.close();
    this.#models.clear();
    if (this.state === "READY") this.#transition("STOPPING", "DEBUG");
    if (this.state !== "STOPPED") this.#transition("STOPPED");
  }
  recognize(source: unknown): never {
    void source;
    throw new UnsupportedOperationError(
      "Recognition requires a future backend",
    );
  }
}

export interface PCMReport {
  schema_version: typeof schemaVersion;
  status: "processed";
  source_id: string;
  timestamp_us: number;
  sample_rate: number;
  channels: number;
  sample_count: number;
  duration_us: number;
  quality: {
    peak: number;
    rms: number;
    clipping_ratio: number;
    silence_ratio: number;
  };
}

/** Measure interleaved signed 16-bit samples. No file or device access. */
export function measurePCM(
  samples: Int16Array,
  sample_rate: number,
  channels: number,
  source_id = "audio",
  timestamp_us = 0,
  options: Partial<ERSConfig> = {},
): PCMReport {
  const limits = resolve(options);
  if (
    !(samples instanceof Int16Array) ||
    !samples.length ||
    !Number.isInteger(sample_rate) ||
    sample_rate < 8000 ||
    sample_rate > 192000 ||
    !Number.isInteger(channels) ||
    channels < 1 ||
    channels > 8 ||
    samples.length % channels !== 0 ||
    !Number.isSafeInteger(timestamp_us) ||
    timestamp_us < 0 ||
    typeof source_id !== "string" ||
    !/^[A-Za-z0-9_-]{1,128}$/.test(source_id)
  )
    throw new InvalidInputError("Check PCM metadata");
  if (samples.byteLength > limits.max_input_bytes)
    throw new ResourceError("Reduce encoded input size");
  const sample_count = samples.length / channels;
  if (sample_count > 600 * sample_rate)
    throw new InvalidInputError("Reduce PCM duration");
  let peak = 0,
    energy = 0,
    clipped = 0,
    silent = 0;
  for (const sample of samples) {
    const value = Math.abs(sample) / 32768;
    peak = Math.max(peak, value);
    energy += value * value;
    if (value >= 32767 / 32768) clipped++;
    if (value < 0.001) silent++;
  }
  return {
    schema_version: schemaVersion,
    status: "processed",
    source_id,
    timestamp_us,
    sample_rate,
    channels,
    sample_count,
    duration_us: Math.floor((sample_count * 1e6) / sample_rate),
    quality: {
      peak,
      rms: Math.sqrt(energy / samples.length),
      clipping_ratio: clipped / samples.length,
      silence_ratio: silent / samples.length,
    },
  };
}
import { createHash } from "node:crypto";

export type Recognition = {
  schema_version: "1.0.0";
  modality: "vision" | "audio";
  status: "success" | "abstained";
  prediction: { label_id: string } | null;
  confidence: number | null;
  uncertainty: {
    status: "accepted" | "ambiguous" | "unknown" | "insufficient_evidence";
    entropy: number | null;
    calibration: "experimental_temperature";
  };
  model: { model_id: string; model_version: string; stage: "TRAINED" };
  input_quality: number;
  timestamp_us: number;
  end_us: null;
  frame_index: null;
  metadata: {
    sha256: string;
    labels: string[];
    probabilities: number[];
    scope: "research" | "synthetic";
    taxonomy_version: "1.0.0";
  };
};
export class Network {
  #values: number[];
  #labels: string[];
  #policy: number[];
  readonly #info;
  constructor(payload: Uint8Array, pin: string, experimental = false) {
    const bad = () =>
      new ModelUnavailableError("Invalid or untrusted EON3 model");
    if (
      experimental !== true ||
      !(payload instanceof Uint8Array) ||
      payload.byteLength > 2000000
    )
      throw bad();
    const bytes = Buffer.from(payload);
    if (
      createHash("sha256").update(bytes).digest("hex") !== pin ||
      bytes.some((x) => x > 127)
    )
      throw bad();
    const fields = bytes.toString("ascii").trim().split(/\s+/);
    const [magic, modality, model_id, model_version, scope] = fields;
    const side = Number(fields[5]),
      k = Number(fields[6]);
    const valid = (s: string) => /^[A-Za-z0-9_-]{1,128}$/.test(s);
    if (
      magic !== "EON3" ||
      (modality !== "vision" && modality !== "audio") ||
      (scope !== "synthetic" && scope !== "research") ||
      !valid(model_id) ||
      model_version.length > 32 ||
      !/^\d+\.\d+\.\d+$/.test(model_version) ||
      !Number.isInteger(side) ||
      side < 12 ||
      side > 32 ||
      !Number.isInteger(k) ||
      k < 2 ||
      k > 32
    )
      throw bad();
    this.#labels = fields.slice(7, 7 + k);
    this.#policy = fields.slice(7 + k, 12 + k).map(Number);
    this.#values = fields.slice(12 + k).map(Number);
    const [temp, ...thresholds] = this.#policy;
    if (
      this.#labels.some((x) => !valid(x)) ||
      new Set(this.#labels).size !== k ||
      !(temp >= 0.25 && temp <= 8) ||
      thresholds.some((x) => !(x >= 0 && x <= 1)) ||
      this.#values.length !== side * side * (k + 32) + 32 + 512 + 16 + 17 * k ||
      this.#values.some((x) => !(Math.abs(x) <= 100))
    )
      throw bad();
    this.#info = Object.freeze({
      model_id,
      model_version,
      scope,
      modality,
      side,
      sha256: pin,
    } as const);
  }
  get metadata() {
    return this.#info;
  }
  close() {
    this.#values = [];
  }
  predict(
    x: Float64Array,
    input_quality: number,
    timestamp_us = 0,
  ): Recognition {
    const { side, modality, model_id, model_version, sha256, scope } =
      this.#info;
    if (!this.#values.length) throw new RuntimeError("Network closed");
    if (
      !(x instanceof Float64Array) ||
      x.length !== side * side ||
      !x.every((v) => v >= 0 && v <= 1) ||
      typeof input_quality !== "number" ||
      !(input_quality >= 0 && input_quality <= 1) ||
      !Number.isSafeInteger(timestamp_us) ||
      timestamp_us < 0
    )
      throw new InvalidInputError("Check tensor, quality and timestamp");
    const [temperature, minimum, margin, radius, quality] = this.#policy;
    const labels = [...this.#labels];
    let pos = 0,
      dist = Infinity;
    for (let i = 0; i < labels.length; i++) {
      let sum = 0;
      for (const v of x) {
        const d = v - this.#values[pos++];
        sum += d * d;
      }
      dist = Math.min(dist, Math.sqrt(sum / x.length));
    }
    const layer = (a: Float64Array, count: number, relu = true) => {
      const y = new Float64Array(count);
      for (const v of a)
        for (let j = 0; j < count; j++) y[j] += v * this.#values[pos++];
      for (let j = 0; j < count; j++) {
        y[j] += this.#values[pos++];
        if (relu) y[j] = Math.max(0, y[j]);
      }
      return y;
    };
    const z = layer(layer(layer(x, 32), 16), labels.length, false);
    const max = Math.max(...z);
    const scores = Array.from(z, (v) => Math.exp((v - max) / temperature));
    const total = scores.reduce((a, b) => a + b);
    const p = scores.map((v) => v / total);
    const [best, second] = [...p].sort((a, b) => b - a);
    const insufficient = input_quality < quality || input_quality === 0;
    const state = insufficient
      ? "insufficient_evidence"
      : dist > radius
        ? "unknown"
        : best - second < margin
          ? "ambiguous"
          : best < minimum
            ? "unknown"
            : "accepted";
    const entropy = Math.min(
      1,
      -p.reduce((sum, v) => sum + v * Math.log(Math.max(v, 1e-300)), 0) /
        Math.log(p.length),
    );
    return {
      schema_version: schemaVersion,
      modality,
      status: state === "accepted" ? "success" : "abstained",
      prediction:
        state === "accepted" ? { label_id: labels[p.indexOf(best)] } : null,
      confidence: insufficient ? null : best,
      uncertainty: {
        status: state,
        entropy: insufficient ? null : entropy,
        calibration: "experimental_temperature",
      },
      model: { model_id, model_version, stage: "TRAINED" },
      input_quality,
      timestamp_us,
      end_us: null,
      frame_index: null,
      metadata: {
        sha256,
        labels,
        probabilities: insufficient ? [] : p,
        scope,
        taxonomy_version: "1.0.0",
      },
    };
  }
}
