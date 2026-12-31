import {
  ConfigurationError,
  InvalidInputError,
  ResourceError,
  RuntimeError,
  type Recognition,
} from "./index.js";
const kinds = ["vision", "audio", "video"] as const;
type Kind = (typeof kinds)[number];
export type Observation = { kind: Kind; result: Recognition };
const strategies = [
  "late",
  "reliability",
  "uncertainty",
  "temporal",
  "missing",
  "full",
] as const;
const defaults = {
  strategy: "full" as (typeof strategies)[number],
  quality: 0.2,
  entropy: 0.95,
  conflict: 0.5,
  frames: 64,
  period_us: 100000,
  window_us: 2000000,
  tolerance_us: 250000,
  capacity: 4,
  timeout_ms: 30000,
};
export type FusionOptions = Partial<typeof defaults>;
function config(options: FusionOptions) {
  const o = { ...defaults, ...options };
  if (
    Object.keys(o).some((k) => !Object.hasOwn(defaults, k)) ||
    !strategies.includes(o.strategy) ||
    ![o.quality, o.conflict, o.entropy].every(
      (x) => Number.isFinite(x) && x > 0 && x <= 1,
    ) ||
    ![
      [o.frames, 1, 1024],
      [o.period_us, 1000, o.window_us],
      [o.window_us, 1000, 60000000],
      [o.tolerance_us, 0, 60000000],
      [o.capacity, 1, 64],
      [o.timeout_ms, 1, 600000],
    ].every(([v, a, b]) => Number.isInteger(v) && v >= a && v <= b)
  )
    throw new ConfigurationError("Invalid fusion configuration");
  return o;
}
function check(ok: unknown): asserts ok {
  if (!ok) throw new InvalidInputError("Invalid observation");
}
const unit = (x: number) => Number.isFinite(x) && x >= 0 && x <= 1;
const sum = (a: number[]) => a.reduce((v, w) => v + w, 0);
const best = (a: number[]) => a.indexOf(Math.max(...a));
const distance = (a: number[], b: number[]) =>
  sum(a.map((x, i) => Math.abs(x - b[i]))) / 2;
function exact(value: object, keys: string) {
  const fields = keys.split(" ");
  check(
    value &&
      Object.keys(value).length === fields.length &&
      fields.every((k) => Object.hasOwn(value, k)),
  );
}
export function normalize(event: Observation) {
  exact(event, "kind result");
  const { kind, result: r } = event;
  exact(
    r,
    "schema_version modality status prediction confidence uncertainty model input_quality timestamp_us end_us frame_index metadata",
  );
  exact(r.metadata, "labels probabilities scope taxonomy_version sha256");
  exact(r.model, "stage model_id model_version");
  exact(r.uncertainty, "status calibration entropy");
  if (r.prediction !== null) exact(r.prediction, "label_id");
  check(
    r.end_us === null &&
      r.frame_index === null &&
      Array.isArray(r.metadata.labels) &&
      Object.keys(r.metadata.labels).length === 3,
  );
  const audio = kind === "audio",
    base = audio ? "audio" : "vision";
  const labels = audio
    ? ["tone_down", "tone_level", "tone_up"]
    : ["icon_up", "icon_flat", "icon_down"];
  check(
    kinds.includes(kind) &&
      r?.modality === base &&
      r.schema_version === "1.0.0" &&
      r.model?.model_id === "ers-" + base + "-synthetic" &&
      r.model.model_version === "0.1.0" &&
      r.model.stage === "TRAINED" &&
      r.metadata?.scope === "synthetic" &&
      r.metadata.taxonomy_version === "1.0.0" &&
      r.metadata.sha256 ===
        (audio
          ? "19134d33eff1c6ffdaa401047a6619cd9d4f0653484226f990d95f2de5e1479e"
          : "c0d2927b657ab9e50abeb9d774e4958afc67dae63dab9859e5ed65d91320e0be") &&
      r.metadata.labels?.length === 3 &&
      labels.every((l, i) => r.metadata.labels[i] === l) &&
      Number.isSafeInteger(r.timestamp_us) &&
      r.timestamp_us >= 0 &&
      unit(r.input_quality) &&
      r.uncertainty?.calibration === "experimental_temperature",
  );
  const p = r.metadata.probabilities,
    u = r.uncertainty;
  check(Array.isArray(p) && Object.keys(p).length === p.length);
  if (!p.length) {
    check(
      u.status === "insufficient_evidence" &&
        r.status === "abstained" &&
        r.prediction === null &&
        u.entropy === null &&
        r.confidence === null,
    );
    return [];
  }
  check(
    p.length === 3 &&
      p.every(unit) &&
      Math.abs(sum(p) - 1) < 1e-9 &&
      r.confidence !== null &&
      unit(r.confidence) &&
      Math.abs(Math.max(...p) - r.confidence) < 1e-9 &&
      u.entropy !== null &&
      unit(u.entropy) &&
      Math.abs(
        u.entropy + sum(p.map((x) => (x ? x * Math.log(x) : 0))) / Math.log(3),
      ) < 1e-8,
  );
  if (u.status !== "accepted") {
    check(
      ["unknown", "ambiguous"].includes(u.status) &&
        r.status === "abstained" &&
        r.prediction === null,
    );
    return [];
  }
  const sorted = [...p].sort((a, b) => b - a);
  check(
    r.status === "success" &&
      r.prediction?.label_id === labels[best(p)] &&
      r.input_quality >= 0.15 &&
      sorted[0] >= (audio ? 0.95 : 0.6724688569243401) &&
      sorted[0] - sorted[1] >= 0.3,
  );
  return audio ? [...p].reverse() : [...p];
}
export interface Channel {
  status: string;
  reliability: number | null;
  entropy: number | null;
  stability: number | null;
  missing: number;
  weight: number;
  scores: number[];
  first: number | null;
  last: number | null;
  evidence: Observation[];
}
function assess(rows: Observation[], o: typeof defaults): Channel {
  const c: Channel = {
    status: "UNAVAILABLE",
    reliability: null,
    entropy: null,
    stability: null,
    missing: 0,
    weight: 0,
    scores: [],
    first: null,
    last: null,
    evidence: [],
  };
  if (!rows.length) return c;
  try {
    check(
      rows[0].kind === "video" ? rows.length <= o.frames : rows.length === 1,
    );
    const data = rows
      .map((v, i) => {
        const p = normalize(v);
        check(!i || v.result.timestamp_us > rows[i - 1].result.timestamp_us);
        return { v, p };
      })
      .filter(
        ({ v }) =>
          v.result.timestamp_us >=
          rows[rows.length - 1].result.timestamp_us - o.window_us,
      );
    c.evidence = data.map((x) => x.v);
    for (let i = 1; i < data.length; i++)
      c.missing += Math.max(
        0,
        Math.round(
          (data[i].v.result.timestamp_us - data[i - 1].v.result.timestamp_us) /
            o.period_us,
        ) - 1,
      );
    const good = data.filter(
      ({ v, p }) =>
        p.length &&
        v.result.input_quality >= o.quality &&
        Number(v.result.uncertainty.entropy) <= o.entropy,
    );
    const n = good.length;
    if (!n) {
      c.status = "INSUFFICIENT_EVIDENCE";
      return c;
    }
    c.first = good[0].v.result.timestamp_us;
    c.last = good[n - 1].v.result.timestamp_us;
    const q = sum(good.map((x) => x.v.result.input_quality)) / n;
    c.reliability = (q * n) / (data.length + c.missing);
    c.entropy =
      sum(good.map((x) => Number(x.v.result.uncertainty.entropy))) / n;
    c.status =
      n < data.length + c.missing || q < 0.5 ? "DEGRADED" : "MODEL_UNVALIDATED";
    c.scores = [0, 1, 2].map((i) => sum(good.map((x) => x.p[i])) / n);
    if (n > 1)
      c.stability =
        1 -
        sum(good.slice(1).map((x, i) => distance(x.p, good[i].p))) / (n - 1);
    c.weight = o.strategy === "late" ? 1 : c.reliability;
    if (["full", "uncertainty"].includes(o.strategy)) c.weight *= 1 - c.entropy;
    if (["full", "temporal"].includes(o.strategy)) c.weight *= c.stability ?? 1;
    if (c.weight <= 1e-12) c.weight = 0;
  } catch {
    c.status = "INVALID";
  }
  return c;
}
export function fuse(rows: Observation[], options: FusionOptions = {}) {
  const o = config(options);
  check(
    Array.isArray(rows) &&
      rows.length <= o.frames + 2 &&
      rows.every((x) => kinds.includes(x?.kind)),
  );
  const modalities = kinds.map((k) =>
    assess(
      rows.filter((v) => v.kind === k),
      o,
    ),
  );
  const anchor = Math.max(
    ...modalities.map(
      (m) => m.first ?? m.evidence.at(-1)?.result.timestamp_us ?? 0,
    ),
  );
  for (const m of modalities)
    if (m.last !== null && m.last + o.tolerance_us < anchor) {
      m.weight = 0;
      m.status = "MISALIGNED";
    }
  if (
    ["full", "missing"].includes(o.strategy) &&
    modalities[0].weight &&
    modalities[2].weight
  ) {
    modalities[0].weight /= 2;
    modalities[2].weight /= 2;
  }
  const total = sum(modalities.map((m) => m.weight));
  const used = modalities.filter((m) => m.weight);
  for (const m of used) m.weight /= total;
  let peak: number | null = null,
    different = false;
  for (let i = 0; i < used.length; i++)
    for (let j = 0; j < i; j++) {
      const a = used[i].scores,
        b = used[j].scores;
      peak = Math.max(peak ?? 0, distance(a, b));
      different ||= best(a) !== best(b);
    }
  const conflict =
    peak === null
      ? modalities.some((m) => m.status === "MISALIGNED")
        ? "UNASSESSABLE"
        : "INSUFFICIENT_INFORMATION"
      : peak >= o.conflict
        ? "SIGNIFICANT_DISAGREEMENT"
        : peak >= o.conflict / 2 || different
          ? "MINOR_DISAGREEMENT"
          : "NO_CONFLICT_DETECTED";
  const scores = total
    ? [0, 1, 2].map((i) => sum(used.map((m) => m.weight * m.scores[i])))
    : [];
  const sorted = [...scores].sort((a, b) => b - a);
  const category = !total
    ? "INSUFFICIENT_EVIDENCE"
    : conflict === "SIGNIFICANT_DISAGREEMENT" || sorted[0] - sorted[1] < 0.05
      ? "AMBIGUOUS_MULTIMODAL_EVIDENCE"
      : ["fixture_up", "fixture_level", "fixture_down"][best(scores)];
  return {
    schema_version: "1.0",
    status:
      used.length === 3
        ? "COMPLETED"
        : modalities.some((m) => m.evidence.length)
          ? "PARTIALLY_COMPLETED"
          : "FAILED",
    category,
    scores,
    conflict,
    distance: peak,
    weights: modalities.map((m) => m.weight),
    probabilities_validated: false,
    strategy: o.strategy,
    modalities,
    uncertainty: {
      calibration: "UNVALIDATED",
      entropy: modalities.map((m) => m.entropy),
    },
    explanation: {
      used: kinds.filter((_, i) => modalities[i].weight),
      excluded: kinds.filter((_, i) => !modalities[i].weight),
    },
  };
}
export type FusionResult = ReturnType<typeof fuse>;
export class FusionStream {
  #o: typeof defaults;
  #chain = Promise.resolve();
  #count = 0;
  #closed = false;
  #cancel = false;
  #rows: Observation[] = [];
  constructor(options: FusionOptions = {}) {
    this.#o = config(options);
  }
  get queueDepth() {
    return this.#count;
  }
  async submit(v: Observation) {
    if (this.#closed) throw new RuntimeError("Closed stream");
    if (this.#count >= this.#o.capacity) throw new ResourceError("Queue full");
    normalize(v);
    const event = structuredClone(v);
    const deadline = performance.now() + this.#o.timeout_ms;
    this.#count++;
    const job = this.#chain.then(async () => {
      await new Promise<void>((resolve) => setImmediate(resolve));
      if (this.#cancel || performance.now() >= deadline)
        throw new ResourceError("Cancelled or expired");
      const old = this.#rows.filter((x) => x.kind === event.kind);
      check(
        !old.length ||
          old[old.length - 1].result.timestamp_us < event.result.timestamp_us,
      );
      const next = this.#rows.filter((x) => x.kind !== event.kind);
      if (event.kind === "video")
        next.push(...[...old, event].slice(-this.#o.frames));
      else next.push(event);
      const result = fuse(next, this.#o);
      if (performance.now() >= deadline)
        throw new ResourceError("Processing timeout");
      this.#rows = next;
      return structuredClone(result);
    });
    this.#chain = job.then(
      () => {},
      () => {},
    );
    try {
      return await job;
    } finally {
      this.#count--;
    }
  }
  async stop(cancel = false) {
    this.#closed = true;
    this.#cancel ||= cancel;
    await this.#chain;
    this.#rows = [];
  }
}

export function serialize(value: FusionResult): string {
  const {
    schema_version,
    status,
    category,
    conflict,
    strategy,
    probabilities_validated,
    distance,
    scores,
    weights,
  } = value;
  const evidence = value.modalities.flatMap((m) =>
    m.evidence.map((event) => {
      normalize(event);
      return { ...event.result, modality: event.kind };
    }),
  );
  check(
    evidence.length <= 1026 &&
      probabilities_validated === false &&
      weights.length === 3 &&
      [...scores, ...weights].every(Number.isFinite),
  );
  return JSON.stringify({
    schema_version: "1.0.0",
    decision: {
      schema_version,
      status,
      category,
      conflict,
      strategy,
      probabilities_validated,
      distance,
      scores,
      weights,
    },
    evidence,
  });
}
