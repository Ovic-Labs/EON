import { Windows } from "./stream.js";
const $ = (id) => document.getElementById(id);
const glyphs = {
  panel: "M3 4H21V20H3Z M9 4V20",
  home: "M3 3H10V10H3Z M14 3H21V10H14Z M3 14H10V21H3Z M14 14H21V21H14Z",
  camera:
    "M3 6H15A1 1 0 0 1 16 7V17A1 1 0 0 1 15 18H3A1 1 0 0 1 2 17V7A1 1 0 0 1 3 6Z M16 10L22 6V18L16 14",
  snap: "M3 7H7L9 4H15L17 7H21V20H3Z M16 13A4 4 0 1 1 8 13A4 4 0 1 1 16 13",
  image:
    "M3 3H21V21H3Z M3 17L8 12L12 16L17 10L21 14 M10 8A1.5 1.5 0 1 1 7 8A1.5 1.5 0 1 1 10 8",
  audio: "M3 10V14M7 5V19M11 2V22M15 7V17M19 5V19M23 11V13",
  video: "M3 4H21V20H3Z M10 9L15 12L10 15Z",
  layers: "M2 7L12 2L22 7L12 12Z M2 12L12 17L22 12 M2 17L12 22L22 17",
  history: "M3 11A9 9 0 1 1 6 19 M3 5V11H9 M12 7V12L15 14",
  cube: "M12 2L21 7V17L12 22L3 17V7Z M3 7L12 12L21 7M12 12V22M7.5 4.5L16.5 9.5",
  pulse: "M2 12H7L10 3L14 21L17 12H22",
  settings:
    "M3 6H8M12 6H21M3 12H14M18 12H21M3 18H6M10 18H21M8 4H12V8H8ZM14 10H18V14H14ZM6 16H10V20H6Z",
  moon: "M20.8 14A9 9 0 0 1 10 3.2A9 9 0 1 0 20.8 14Z",
  sun: "M17 12A5 5 0 1 0 7 12A5 5 0 1 0 17 12M12 2V4M12 20V22M2 12H4M20 12H22M5 5L6 6M18 18L19 19M5 19L6 18M18 6L19 5",
  shield: "M12 2L21 6V11Q21 18 12 22Q3 18 3 11V6Z M8 12L11 15L16 9",
  flask: "M8 3H16M10 3V10L4 19Q3 21 6 21H18Q21 21 20 19L14 10V3M8 14H16",
  cpu: "M5 5H19V19H5ZM9 9H15V15H9ZM9 2V5M15 2V5M9 19V22M15 19V22M2 9H5M2 15H5M19 9H22M19 15H22",
  x: "M6 6L18 18M18 6L6 18",
  stop: "M5 5H19V19H5Z",
  pause: "M8 5V19M16 5V19",
  play: "M6 4L19 12L6 20Z",
  next: "M9 5L16 12L9 19",
  upload: "M12 16V3M6 9L12 3L18 9M3 15V21H21V15",
  mic: "M9 6A3 3 0 0 1 15 6V12A3 3 0 0 1 9 12ZM5 11V12A7 7 0 0 0 19 12V11M12 19V22",
  chart: "M4 20V11M10 20V5M16 20V9M22 20V2",
  time: "M21 13A9 9 0 1 1 3 13A9 9 0 1 1 21 13M12 13L16 9M10 1H14",
  bolt: "M13 2L4 14H11L10 22L20 9H13Z",
  code: "M7 7L2 12L7 17M17 7L22 12L17 17M14 4L10 20",
};
const icon = (k) =>
  '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' +
  glyphs[k] +
  '"/></svg>';
document
  .querySelectorAll("[data-i]")
  .forEach((el) => el.insertAdjacentHTML("afterbegin", icon(el.dataset.i)));
const pages = {
  overview: [
    "Overview",
    "home",
    "Inspect the local inference environment and choose a test.",
  ],
  live: [
    "Live Preview",
    "camera",
    "Capture one frame or analyze the camera feed at intervals.",
  ],
  vision: [
    "Image Testing",
    "image",
    "Inspect image quality, orientation and face candidates.",
  ],
  audio: [
    "Audio Testing",
    "audio",
    "Record or upload up to four seconds of sound.",
  ],
  video: [
    "Video Testing",
    "video",
    "Inspect frame timestamps, quality and face detections.",
  ],
  multi: [
    "Multimodal Testing",
    "layers",
    "Inspect aligned inputs and check which signals can be fused.",
  ],
  history: [
    "Inference History",
    "history",
    "Inspect up to 30 local analyses from this tab.",
  ],
  model: [
    "Model Information",
    "cube",
    "Local registry, lifecycle and supported labels.",
  ],
  diagnostics: [
    "Diagnostics",
    "pulse",
    "Measurements from the local Python process.",
  ],
  settings: ["Settings", "settings", "Preferences apply only to this tab."],
};
const groups = {
  overview: "Workspace",
  vision: "Testing",
  history: "Monitoring",
};
const titles = { vision: "Image", audio: "Audio", video: "Video" };
const kinds = Object.keys(titles);
const escapeText = (s) =>
  String(s).replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const fmt = (n, u = "") =>
  Number.isFinite(n) ? Number(n.toFixed(2)) + u : "—";
const human = (s) =>
  s
    ? String(s)
        .toLowerCase()
        .replaceAll("_", " ")
        .replace(/^./, (x) => x.toUpperCase())
    : "—";
const rows = (o) =>
  "<dl>" +
  Object.entries(o)
    .map(
      ([k, v]) =>
        "<div><dt>" +
        escapeText(k) +
        "</dt><dd>" +
        escapeText(v ?? "—") +
        "</dd></div>",
    )
    .join("") +
  "</dl>";
const code = (obj) =>
  "<pre>" + escapeText(JSON.stringify(obj, null, 2)) + "</pre>";
const btn = (id, text, ic, cl = "") =>
  '<button class="btn ' +
  cl +
  '" id="' +
  id +
  '">' +
  (ic ? icon(ic) : "") +
  text +
  "</button>";
const bar = (title, ic, extra = "") =>
  '<div class="bar"><h2>' + icon(ic) + title + "</h2>" + extra + "</div>";
const tag = (id, t) => '<span class="tag" id="' + id + '">' + t + "</span>";
const listen = (id, fn) => {
  if ($(id)) $(id).onclick = fn;
};
const show = (id, v) => {
  if ($(id)) $(id).hidden = !v;
};
const text = (id, t) => {
  if ($(id)) $(id).textContent = t;
};
const set = (id, s) => {
  if ($(id)) $(id).innerHTML = s;
};
let page = "live",
  health = null,
  online = false,
  active = null,
  latest = null,
  epoch = 0,
  history = [];
let files = {},
  urls = {},
  enabled = {},
  capture = null,
  cam = null,
  mic = null,
  pendingDevice = false,
  paused = false,
  mode = "manual",
  continuous = false,
  interval = 1000,
  progressTimer,
  loopTimer,
  remember = true;
const errors = {
  STALE_WINDOW: "This audio window was already received. Restart live audio.",
  STREAM_EXPIRED: "The local audio stream expired. Restart live audio.",
  INFERENCE_FAILED:
    "The model could not process this input. Check Diagnostics.",
  ERS_001:
    "Invalid, damaged or incomplete input. Check the format, length and dimensions, then retry.",
  ERS_004: "Resource limit reached. Use a shorter clip or a smaller file.",
  ERS_005:
    "Model unavailable. Check the local registry and pins, then restart the backend.",
  ERS_006: "Unsupported media. Convert to a listed format and retry.",
  SIZE: "Input exceeds 16 MiB. Select smaller files.",
  BUSY: "The worker is busy. Wait for it to finish, then retry.",
  CANCELLED: "Inference cancelled. Run again when ready.",
  TIMEOUT: "Processing timed out. Use shorter or smaller media and retry.",
  INTERNAL:
    "The backend could not process this request. Check Diagnostics before retrying.",
  TRANSPORT:
    "The request could not reach the service. Check the connection and retry.",
  BACKEND_UNAVAILABLE:
    "The local preview could not be reached. Start the preview service and retry the connection.",
  BAD_RESPONSE:
    "Unexpected preview response. Check the server version and local address, then refresh.",
  AUDIO_ENDPOINT:
    "The service did not verify its audio upload route. Restart the current preview and retry.",
  HEALTH_TIMEOUT:
    "The local service did not respond within 4 seconds. Retry the connection.",
  CLIENT_ERROR:
    "The browser could not process the request or result. Refresh the dashboard and retry.",
  AUDIO_READ:
    "The selected audio file changed or is no longer readable. Choose the file again.",
  INVALID_AUDIO:
    "Invalid audio. Choose an intact WAV or FLAC up to four seconds.",
  UPLOAD_FAILED:
    "The request failed while the service is reachable. Check the selected media and retry.",
  NO_JOB: "This request is no longer running.",
  TRUNCATED: "Incomplete upload. Retry the request.",
  ORIGIN: "Request blocked. Open the local 127.0.0.1 address directly.",
};
function warn(s = "") {
  text("error", s);
  show("error", !!s);
}
function explain(k) {
  return (
    (errors[k] || "Request failed. Check Diagnostics and retry.") +
    " (" +
    k +
    ")"
  );
}
function modal(title, html) {
  text("dialogTitle", title);
  set("content", html);
  if (!$("modal").open) $("modal").showModal();
}
listen("close", () => $("modal").close());
listen("menu", () =>
  document.body.classList.toggle(innerWidth <= 1060 ? "open" : "collapse"),
);
listen("shade", () => document.body.classList.remove("open"));
listen("theme", () =>
  set("theme", icon(document.body.classList.toggle("dark") ? "sun" : "moon")),
);
listen("connection", () => go("diagnostics"));
listen("models", () => go("model"));
for (const [id, [title, ic]] of Object.entries(pages)) {
  const parent = $(id === "settings" ? "bottom" : "nav");
  parent.insertAdjacentHTML(
    "beforeend",
    (groups[id] ? "<small>" + groups[id] + "</small>" : "") +
      '<button id="nav-' +
      id +
      '" class="navitem">' +
      icon(ic) +
      title +
      "</button>",
  );
  listen("nav-" + id, () => go(id));
}
$("bottom").insertAdjacentHTML(
  "beforeend",
  '<div class="build row">' +
    icon("cpu") +
    '<div><b id="version">ERS SDK</b><br>Local runtime · CPU</div></div>',
);

const errorCode = (e) =>
  e.name === "TimeoutError"
    ? "TIMEOUT"
    : Object.hasOwn(errors, e.message)
      ? e.message
      : "CLIENT_ERROR";

const memoryTickets = new WeakMap();
let selectedObservation = null;
function selectObservation(value) {
  selectedObservation = value;
  show("memorySave", !!value);
  show("chooseMemory", !value && memoryTickets.has(latest));
  if ($("memoryKey")) $("memoryKey").value = "";
  text(
    "memoryChoice",
    value
      ? "Selected " + value.id.slice(0, 8) + " · " + value.estimate.timestamp
      : "",
  );
}
async function saveObservation() {
  const chosen = selectedObservation;
  const ticket = memoryTickets.get(chosen);
  const key = $("memoryKey");
  const button = $("saveMemory");
  if (!ticket || button.disabled) return;
  const pair = key.value;
  key.value = "";
  const note = $("memoryNote");
  const id = chosen.id.slice(0, 8);
  note.textContent = "Saving observation " + id + "…";
  button.disabled = true;
  try {
    const reply = await api("memory", {
      id: requestId(),
      body: "",
      headers: { "X-ERS-Pair": pair, "X-ERS-Observation": ticket },
    });
    if (
      !["MEMORY_CREATED_WITH_UNCERTAINTY", "MEMORY_ALREADY_EXISTS"].includes(
        reply.status,
      )
    )
      throw Error("BAD_RESPONSE");
    memoryTickets.delete(chosen);
    if (selectedObservation === chosen) selectObservation(null);
    note.textContent =
      id +
      (reply.status === "MEMORY_ALREADY_EXISTS"
        ? " already saved in EMS."
        : " saved as uncertain in EMS.");
  } catch (e) {
    note.textContent =
      id +
      " · " +
      ({
        PAIRING_DENIED: "Check the pairing key and retry.",
        EMS_BUSY: "Too many attempts. Wait ten seconds and retry.",
        EMS_DENIED: "Check EMS access and consent.",
        EMS_INELIGIBLE: "EMS declined this observation.",
        OBSERVATION_EXPIRED: "Observation expired. Run analysis again.",
      }[e.message] ||
        "Save unconfirmed. Check EMS and retry the same observation.");
  } finally {
    button.disabled = false;
  }
}

async function api(
  path,
  { id = "", body, headers = {}, signal, probe = false } = {},
) {
  const ctrl = new AbortController();
  const abort = () => ctrl.abort();
  signal?.addEventListener("abort", abort, { once: true });
  if (signal?.aborted) abort();
  const timeout = setTimeout(
    () => ctrl.abort(new DOMException("Timed out", "TimeoutError")),
    path === "infer" && !probe ? 38000 : 4000,
  );
  try {
    const res = await fetch("/api/" + path, {
      method: probe ? "HEAD" : body === undefined ? "GET" : "POST",
      body,
      headers: { "X-ERS": "preview-v1", "X-Request-ID": id, ...headers },
      keepalive: path === "cancel" || path === "stream/stop",
      cache: "no-store",
      redirect: "error",
      signal: ctrl.signal,
    });
    if (probe) {
      if (
        !res.ok ||
        res.headers.get("X-ERS-Instance") !== probe.instance ||
        res.headers.get("X-ERS-Audio") !== "wav,flac" ||
        !res.headers.get("Allow")?.split(/,\s*/).includes("POST")
      )
        throw new Error("AUDIO_ENDPOINT");
      return;
    }
    if (!res.headers.get("Content-Type")?.startsWith("application/json"))
      throw Error("BAD_RESPONSE");
    const data = await res.json();
    if (!data || typeof data !== "object") throw Error("BAD_RESPONSE");
    if (!res.ok)
      throw Object.assign(new Error(data.error || "INTERNAL"), {
        status: data.status,
        http: res.status,
      });
    if (path === "infer" || path === "stream/infer") {
      if (
        data.id !== id ||
        res.headers.get("X-Request-ID") !== id ||
        !data.estimate?.modalities
      )
        throw Error("BAD_RESPONSE");
      const ticket = res.headers.get("X-ERS-Observation");
      if (ticket) memoryTickets.set(data, ticket);
      data.serverTiming = res.headers.get("Server-Timing");
    }
    return data;
  } catch (e) {
    if (ctrl.signal.aborted) throw ctrl.signal.reason;
    if (e instanceof SyntaxError) throw Error("BAD_RESPONSE");
    if (e instanceof TypeError) throw Error("TRANSPORT");
    throw e;
  } finally {
    clearTimeout(timeout);
    signal?.removeEventListener("abort", abort);
  }
}

let connection = "CONNECTING",
  connectionFailure = "",
  microphonePermission = "Not requested",
  microphoneState = "Idle";
function audioStatus() {
  if (!$("audioState")) return;
  text("audioState", connection);
  $("audioState").className = "tag" + (online ? " good" : "");
  text(
    "audioRoute",
    online
      ? "POST /api/infer · verified"
      : connectionFailure === "AUDIO_ENDPOINT"
        ? "Audio route unavailable"
        : "Audio route unverified",
  );
  text("audioFailure", connectionFailure ? explain(connectionFailure) : "");
  show("audioFailure", !!connectionFailure);
  const m = health?.models?.audio;
  text(
    "audioModel",
    m?.loaded
      ? m.id + " · " + m.version
      : m
        ? "Unavailable · " + human(m.error)
        : "Unverified",
  );
  text("permission", microphonePermission);
  text("micState", microphoneState);
  $("retryConnection").disabled =
    !!active || connection === "CONNECTING" || connection === "RECONNECTING";
}
function connectionState(next, failure = "") {
  connection = next;
  connectionFailure = failure;
  online = next === "ONLINE";
  if (!online) health = null;
  status();
}
function audioPanel() {
  return (
    '<section class="audioLink"><div class="audioHead"><strong>Audio service</strong><span id="audioState" class="tag" role="status"></span>' +
    btn("retryConnection", "Retry connection", null) +
    "</div>" +
    '<div class="small" id="audioRoute"></div><p id="audioFailure" role="alert" hidden></p>' +
    '<dl><div><dt>Acoustic model</dt><dd id="audioModel"></dd></div><div><dt>Microphone access</dt><dd id="permission"></dd></div><div><dt>Recording</dt><dd id="micState"></dd></div></dl>' +
    '<p class="small">WAV or FLAC · up to 4 seconds per clip. Use only authorized audio. Recording stays in this tab until analysis.</p></section>' +
    '<label class="micSelect">Input device<select id="micDevice"><option value="">System default</option></select></label>' +
    (page === "audio"
      ? '<section class="audioLink liveAudio"><div class="audioHead"><strong>Live microphone</strong>' +
        btn("startStream", "Start live audio", "mic", "primary") +
        btn("stopStream", "Stop live audio", "stop", "danger") +
        '</div><p class="small">Starting sends overlapping 2-second windows to this local server every second. Raw audio is discarded.</p>' +
        '<dl><div><dt>Input</dt><dd id="micName">—</dd></div><div><dt>Stream</dt><dd id="streamStatus">Stopped</dd></div><div><dt>Voice activity</dt><dd id="speech">—</dd></div><div><dt>Recent pattern</dt><dd id="trend">—</dd></div><div><dt>Windows</dt><dd id="liveCounts">—</dd></div></dl></section>'
      : "")
  );
}
function status() {
  audioStatus();
  if (["OFFLINE", "ERROR"].includes(connection) && latest) {
    resetResult();
    answer("Disconnected");
  }
  const n = Object.values(health?.models || {}).filter((m) => m.loaded).length;
  const cues = health?.mode === "EXPERIMENTAL_CUES";
  text(
    "scope",
    cues && n
      ? "Experimental models · uncalibrated"
      : "No qualified expression models",
  );
  for (const [id, txt, ok] of [
    [
      "connection",
      online
        ? "Backend connected"
        : connection === "OFFLINE"
          ? "Disconnected"
          : human(connection),
      online,
    ],
    [
      "models",
      online
        ? health.mode === "SIGNAL_ANALYSIS" || (cues && !n)
          ? "Models unavailable"
          : cues
            ? n + " / 3 experimental models"
            : n + " / 2 test models loaded"
        : "Models offline",
      online && n === (cues ? 3 : 2),
    ],
  ]) {
    text(id, txt);
    $(id).className = "status " + (ok ? "good" : "bad");
    $(id).title = txt;
  }
  if (health) text("version", "ERS SDK v" + health.version);
  if (!online && continuous) cancel();
  if (mic?.live && ["OFFLINE", "ERROR"].includes(connection)) {
    endRecording(false);
    warn(explain(connectionFailure));
  }
  updateControls();
  metrics();
  if (["overview", "model", "diagnostics"].includes(page)) info();
}
let polling = null;
async function poll(force = false) {
  if (polling) {
    if (force !== true) return polling;
    await polling;
    if (polling) return polling;
  }
  const retry = force === true || ["OFFLINE", "ERROR"].includes(connection);
  if (retry) connectionState("RECONNECTING", connectionFailure);
  polling = checkHealth(retry).finally(() => {
    polling = null;
  });
  return polling;
}
async function checkHealth(retry) {
  try {
    const id = active?.id;
    const h = await api("health", { id });
    if (
      h.protocol !== "preview-v1" ||
      !/^[0-9a-f]{32}$/.test(h.instance) ||
      !["READY", "RUNNING", "DEGRADED", "MODEL_UNAVAILABLE"].includes(
        h.state,
      ) ||
      typeof h.models?.audio?.loaded !== "boolean" ||
      typeof h.models?.vision?.loaded !== "boolean"
    )
      throw Error("BAD_RESPONSE");
    if (retry || h.instance !== health?.instance || page === "audio")
      await api("infer", { probe: h });
    health = h;
    connectionState("ONLINE");
    if (active?.video && active.id === id && health.progress) {
      const p = health.progress;
      const duration = $("media-video")?.duration;
      text(
        "progressText",
        (p.paused ? "Paused" : "Analyzing") +
          " · " +
          p.frames +
          " sampled frames · " +
          fmt(p.timestamp_us == null ? null : p.timestamp_us / 1e6, " s"),
      );
      if (p.timestamp_us != null && duration > 0 && isFinite(duration))
        $("progress").value = Math.min(0.999, p.timestamp_us / 1e6 / duration);
    }
  } catch (e) {
    const code = errorCode(e);
    if (code === "TRANSPORT") connectionState("OFFLINE", "BACKEND_UNAVAILABLE");
    else connectionState("ERROR", code === "TIMEOUT" ? "HEALTH_TIMEOUT" : code);
  }
}
function resultCard() {
  return (
    '<section id="result" class="card">' +
    bar("Analysis results", "pulse", tag("resultState", "Idle")) +
    '<div id="answer" aria-live="polite"></div>' +
    '<button class="btn" hidden id="chooseMemory">Review for EMS</button><div id="memorySave" hidden><p id="memoryChoice"></p><p>With consent, save the selected estimate and source metadata in EMS for review. No raw media. Available for up to 60 seconds.</p><label>Pairing key <input id="memoryKey" type="password" autocomplete="off" maxlength="128"></label>' +
    btn("saveMemory", "Save uncertain observation") +
    btn("dismissMemory", "Dismiss") +
    '</div><p role="status" id="memoryNote"></p></section>'
  );
}
function metrics() {
  if (!$("metricGrid")) return;
  const d = latest;
  const cells = [
    ["time", "Backend latency", d?.backend_ms, "ms"],
    ["bolt", "Round trip", d?.roundtrip, "ms"],
    ["chart", "Throughput", online ? health?.per_second : null, "req/s"],
    ["cpu", "Process CPU", online ? health?.cpu_percent : null, "%"],
  ];
  set(
    "metricGrid",
    cells
      .map(
        ([ic, k, n, u]) =>
          '<div class="metric"><div class="row">' +
          icon(ic) +
          k +
          "</div><b>" +
          fmt(n) +
          (Number.isFinite(n) ? "<small>" + u + "</small>" : "") +
          "</b></div>",
      )
      .join(""),
  );
}
// Keep small nonzero values visible and avoid rounding near-one scores to certainty.
function formatScore(n) {
  if (!Number.isFinite(n)) return "—";
  if (n > 0 && n < 0.001) return n.toExponential(2);
  if (n < 1 && n > 0.999) return n.toString();
  return n.toFixed(3);
}
function scores(map) {
  const vals = Object.entries(map || {}).filter(
    ([, v]) => Number.isFinite(v) && v >= 0 && v <= 1,
  );
  return vals.length
    ? '<div class="small">Normalized scores · uncalibrated</div>' +
        vals
          .map(
            ([k, v]) =>
              '<div class="score"><div><span>' +
              escapeText(k) +
              "</span><b>" +
              formatScore(v) +
              '</b></div><div class="track"><span style="width:' +
              v * 100 +
              '%"></span></div></div>',
          )
          .join("")
    : "<p>No numerical scores supplied.</p>";
}
function cuePanel(d) {
  const e = d.estimate;
  let html =
    '<div class="prediction"><small class="eyebrow">Experimental · uncalibrated</small><h3>' +
    escapeText(human(e.estimated_signals.category || e.status)) +
    "</h3><p>Observable cues only. Scores describe model outputs, not a person’s feelings.</p></div>";
  for (const k of d.requested) {
    const m = e.modalities[k],
      r = m.evidence.at(-1),
      t = d.timing[k],
      face = d.media[k]?.face_detection;
    html +=
      "<h3>" +
      titles[k] +
      "</h3>" +
      rows({
        Status: human(m.status),
        Reason: human(m.reason),
        "Evidence gate": human(m.reliability?.gate),
        Model: r ? r.model.model_id + " · " + r.model.model_version : null,
        "Model inference": fmt(t?.model_inference_ms, " ms"),
        "Face detection": fmt(t?.face_detection_ms, " ms"),
        Alignment: fmt(t?.crop_ms, " ms"),
      });
    if (k === "audio") {
      const decision = d.media.audio?.decision;
      html += rows({
        "Model qualification": human(r?.model?.stage),
        Calibration: human(r?.uncertainty?.calibration),
        "Calibrated confidence": formatScore(decision?.calibrated_probability),
        "Reliability estimate": formatScore(decision?.reliability),
        "Window start": fmt(d.media.audio?.timestamp_us / 1e6, " s"),
      });
      if (decision) {
        html += rows({
          "Leading score":
            decision.leader + " · " + decision.leader_score.toFixed(4),
          "Score minimum":
            decision.minimum +
            " · " +
            (decision.leader_score >= decision.minimum
              ? "Pass"
              : "Below minimum"),
          "Top-two gap":
            decision.gap.toFixed(4) + " · minimum " + decision.minimum_gap,
          Decision: decision.reason
            ? "Abstain · " + human(decision.reason)
            : "Experimental estimate",
        });
      }
    }
    if (face) {
      html += rows({
        Detector: face.detector.model_id + " · " + face.detector.version,
        Detection: human(face.status),
        "Detector score":
          face.boxes?.map((b) => fmt(b.detection_score)).join(", ") || null,
        Faces: face.boxes?.length,
      });
      if (face.status !== "SUCCESS")
        html +=
          '<p class="note">' +
          escapeText(
            {
              NO_FACE_DETECTED:
                "No candidate passed the detector threshold. Try a clear, well-lit, front-facing view.",
              MULTIPLE_FACES_DETECTED:
                "Multiple faces detected. Use a single face for expression analysis.",
              FACE_TOO_SMALL: "Move closer to the camera.",
              LOW_QUALITY_FACE: "Check the lighting and contrast.",
              LOW_RESOLUTION: "Use a larger image.",
            }[face.status] || human(face.reason),
          ) +
          "</p>";
    }
    if (r && Object.keys(r.scores).length)
      html +=
        '<div class="prediction">' +
        rows({
          [k === "video" ? "Last sampled frame" : "Native label"]:
            r.prediction?.label_id || "Abstained",
          "Normalized entropy": formatScore(r.uncertainty.entropy),
        }) +
        scores(r.scores) +
        (r.raw_logits
          ? "<details><summary>Raw logits</summary>" +
            rows(r.raw_logits) +
            "</details>"
          : "") +
        "</div>";
    if (m.temporal)
      html += rows({
        "Accepted frames": m.temporal.accepted + " / " + m.temporal.sampled,
        "Label changes": m.temporal.changes,
        "Temporal analysis": fmt(m.temporal.analysis_ms, " ms"),
      });
  }
  html += rows({
    Strategy: human(e.fusion.strategy),
    Conflict: human(e.conflict.status),
    Uncertainty: e.uncertainty.sources.map(human).join(", "),
    Abstentions: e.explanation.abstained.join(", ") || "None",
    "Model available": e.explanation.model_available.join(", ") || "None",
  });
  return (
    html +
    "<details open><summary>Signal measurements</summary>" +
    measurements(d) +
    "</details>"
  );
}

let overlays = true;
function drawFaces(d) {
  const canvas = $("faceLayer");
  if (!canvas) return;
  canvas.hidden = true;
  canvas.width = 0;
  const m = d?.media.vision;
  if (!overlays || !m?.face_detection?.boxes?.length || !m.processed_media)
    return;
  canvas.width = m.processed_media.width;
  canvas.height = m.processed_media.height;
  const g = canvas.getContext("2d");
  g.lineWidth = Math.max(2, canvas.width / 240);
  for (const b of m.face_detection.boxes) {
    g.strokeStyle = "#00ecc4";
    g.strokeRect(b.x, b.y, b.width, b.height);
    for (const [x, y] of b.landmarks || []) {
      g.beginPath();
      g.arc(x, y, g.lineWidth, 0, 2 * Math.PI);
      g.fillStyle = "#ffe26d";
      g.fill();
    }
  }
  canvas.hidden = false;
}
function setupOverlay() {
  const image = $("media-vision");
  const target = image || $("webcam");
  if (!target) return;
  let host = target.parentElement;
  if (image) {
    host = document.createElement("div");
    host.className = "photoLayer";
    image.before(host);
    host.append(image);
  }
  host.insertAdjacentHTML(
    "beforeend",
    '<canvas id="faceLayer" hidden aria-hidden="true"></canvas>',
  );
  host.insertAdjacentHTML(
    "afterend",
    '<label class="overlayToggle"><input type="checkbox" id="overlays"> Show face boxes and landmarks</label>',
  );
  $("overlays").checked = overlays;
  $("overlays").onchange = () => {
    overlays = $("overlays").checked;
    drawFaces(latest);
  };
}

function measurements(d) {
  const e = d.estimate;
  let html =
    '<div class="prediction"><small class="eyebrow">Signal analysis</small><h3>Media measurements</h3><p>Expression recognition requires a qualified model. No prediction or confidence is available.</p></div>';
  if (d.mode === "EXPERIMENTAL_CUES") html = "";
  const percent = (x) => (x == null ? "—" : fmt(x * 100, " %"));
  const dims = (m) => m.width + " × " + m.height;
  for (const k of d.requested) {
    const m = d.media[k];
    html += rows({ [titles[k]]: human(e.modalities[k].status) });
    if (!m) continue;
    const q = m.quality_metrics,
      src = m.original_media;
    if (k === "vision")
      html += rows({
        Original: dims(src) + " · " + src.format + " · " + src.mode,
        Processed: dims(m.processed_media) + " · RGB8",
        Alpha: src.has_alpha
          ? percent(q.transparency.nonopaque_fraction) + " non-opaque"
          : "Absent",
        "Face detector": human(m.face_detection.status),
        "Candidate boxes (x, y, w, h)":
          m.face_detection.boxes
            ?.map((b) => [b.x, b.y, b.width, b.height].join(", "))
            .join(" / ") || null,
        Brightness: fmt(q.brightness),
        Contrast: fmt(q.contrast),
        "Laplacian variance": q.blur_score.toPrecision(3),
        Transforms: m.preprocessing_operations.join(" → "),
      });
    if (k === "audio")
      html += rows({
        Format: src.format,
        Preprocessing: m.preprocessing_operations.join(" → "),
        Processed:
          m.processed_media.sample_rate +
          " Hz · " +
          m.processed_media.channels +
          " ch",
        Source:
          src.sample_rate +
          " Hz · " +
          src.channels +
          " ch · " +
          fmt(src.duration_us / 1e6, " s"),
        "RMS level": fmt(q.rms),
        "Clipped samples": percent(q.clipping_ratio),
        "Near-silent samples": percent(q.silence_ratio),
        "Voice activity": percent(m.acoustics.speech_fraction),
        "Frame level contrast": fmt(m.acoustics.level_contrast_db, " dB"),
        "Spectral flatness": fmt(
          e.modalities.audio.evidence[0]?.spectral_gate?.median_flatness,
        ),
        "Median periodicity": fmt(m.acoustics.median_periodicity_hz, " Hz"),
      });
    if (k === "video")
      html += rows({
        "Video processing": human(m.status),
        "Frame size": dims(src),
        "Sampled / decoded": m.selected + " / " + m.decoded,
        Skipped: m.skipped,
        "Sampling throughput": fmt(m.sampled_fps, " fps"),
        "Frames with detections": m.frames.filter(
          (f) => f.face_detection.boxes?.length,
        ).length,
      });
  }
  return (
    html +
    rows({
      Requested: d.requested.map((k) => titles[k]).join(", "),
      Processed: Object.keys(d.media)
        .map((k) => titles[k])
        .join(", "),
      Disabled:
        kinds
          .filter((k) => !d.requested.includes(k))
          .map((k) => titles[k])
          .join(", ") || "None",
      Fusion: human(d.execution),
      Contributions: e.fusion.used.join(", ") || "None",
      "Backend time": fmt(d.backend_ms, " ms"),
      Timestamp: new Date(e.timestamp).toLocaleTimeString(),
      Request: d.id,
    })
  );
}
function summary(d) {
  if (d.mode === "EXPERIMENTAL_CUES")
    return {
      category: d.estimate.estimated_signals.category || d.estimate.status,
    };
  const e = d.estimate,
    single = d.requested.length === 1 && d.requested[0] !== "video",
    r = single ? e.modalities[d.requested[0]].evidence[0] : null;
  const category = r
    ? r.prediction?.label_id || r.uncertainty.status
    : e.estimated_signals.category || e.status;
  const map = r
    ? Object.fromEntries(
        r.metadata.probabilities.map((v, i) => [r.metadata.labels[i], v]),
      )
    : e.estimated_signals.scores;
  return { category, map, r };
}
function shortModels(d) {
  if (d.mode === "SIGNAL_ANALYSIS") return "Unavailable";
  return Object.values(d.estimate.modalities)
    .filter((m) => m.evidence.length)
    .map((m) => m.evidence[0].model)
    .map((m) => m.model_id + " v" + m.model_version)
    .filter((m, i, a) => a.indexOf(m) === i)
    .join(", ");
}
function answer(state = "Idle") {
  if (!$("answer")) return;
  const d = latest;
  if (!d) selectObservation(null);
  show("chooseMemory", !selectedObservation && memoryTickets.has(d));
  text("resultState", d ? human(d.estimate.status) : state);
  $("resultState").className =
    "tag" +
    (d && ["SUCCESS", "COMPLETED"].includes(d.estimate.status) ? " good" : "");
  let html = "";
  if (!d) {
    const busy = state === "Running";
    html =
      '<div class="wait"><h3>' +
      (busy ? "Analyzing input" : state === "Idle" ? "Awaiting input" : state) +
      "</h3><p>" +
      (busy
        ? "Processing locally on the CPU."
        : state === "Idle"
          ? "Analyze an input to inspect the available signals and model status."
          : "No result for this request.") +
      "</p></div>" +
      rows({
        Input: page === "live" ? "Camera" : titles[page] || "Multimodal",
        "Model score": null,
        Uncertainty: null,
        "Processing time": null,
      });
  } else if (d.mode === "EXPERIMENTAL_CUES") {
    html = cuePanel(d);
  } else if (d.mode === "SIGNAL_ANALYSIS") {
    html = measurements(d);
  } else {
    const e = d.estimate,
      { category, map, r } = summary(d);
    html =
      '<div class="prediction"><small class="eyebrow">' +
      ("Fixture test · " + human(d.execution)) +
      "</small><h3>" +
      escapeText(human(category)) +
      "</h3>" +
      scores(map) +
      "</div>";
    html += rows({
      Input: d.requested.map((k) => titles[k]).join(" + "),
      Model: shortModels(d),
      Uncertainty: r
        ? human(r.uncertainty.status) +
          " · entropy " +
          formatScore(r.uncertainty.entropy)
        : e.uncertainty.sources.map(human).join(", "),
      Evidence: e.fusion.used.join(", ") || "Insufficient",
      "Backend time": fmt(d.backend_ms, " ms"),
      Timestamp: new Date(e.timestamp).toLocaleTimeString(),
    });
    if (!r)
      html += rows({
        "Configured strategy": e.fusion.strategy,
        Conflict: human(e.conflict.status),
        Excluded:
          Object.entries(e.explanation.excluded)
            .map(([k, v]) => k + " · " + human(v))
            .join(", ") || "None",
      });
    for (const k of d.requested) {
      const m = e.modalities[k],
        obs = m.evidence.at(-1);
      if (!r)
        html += rows({
          [titles[k]]: obs
            ? (obs.prediction?.label_id || obs.uncertainty.status) +
              " · " +
              human(m.status)
            : human(m.reason),
        });
    }
    if (d.media.audio)
      html += rows({
        "Source audio":
          d.media.audio.sample_rate +
          " Hz · " +
          d.media.audio.channels +
          " ch · " +
          fmt(d.media.audio.duration_us / 1e6, " s"),
      });
    if (d.media.video) {
      const v = d.media.video;
      html += rows({
        "Sampled / decoded": v.selected + " / " + v.decoded,
        Skipped: v.skipped,
        "Sampling throughput": fmt(v.sampled_fps, " fps"),
        Continuity: fmt(e.modalities.video.temporal?.continuity),
        "Temporal stability": fmt(e.modalities.video.temporal?.stability),
      });
    }
  }
  drawFaces(d);
  set("answer", html + btn("details", "Inspect result", "code", "wide"));
  $("details").disabled = !d;
  listen("details", () => inspect(d));
}
function inspect(d) {
  const e = d.estimate;
  let html = rows({
    Request: d.id,
    Mode: human(d.mode),
    Execution: human(d.execution),
    "Config SHA-256": d.config_sha256,
    "Preprocessing SHA-256": e.processing.preprocessing_sha256,
    "Server timing (ms)": d.serverTiming,
    Timestamp: e.timestamp,
    Outcome: human(e.status),
    Model: shortModels(d),
    "Browser round trip": fmt(d.roundtrip, " ms"),
    "Browser end to end": fmt(d.endToEnd, " ms"),
    "Backend processing": fmt(d.backend_ms, " ms"),
    "SDK fusion": fmt(e.processing.fusion_ms, " ms"),
    Calibration: e.uncertainty.calibration,
  });
  for (const k of d.requested) {
    const m = e.modalities[k],
      t = d.timing[k];
    html +=
      "<details open><summary>" +
      titles[k] +
      " · " +
      human(m.status) +
      "</summary>" +
      rows({
        Decode: fmt(t?.decode_ms, " ms"),
        "Audio decode + preprocessing": fmt(t?.decode_and_preprocess_ms, " ms"),
        "Face detection": fmt(t?.face_detection_ms, " ms"),
        "Acoustic features": fmt(t?.feature_ms, " ms"),
        Preprocessing: fmt(t?.preprocess_ms, " ms"),
        "Model inference": fmt(t?.model_inference_ms, " ms"),
        Alignment: fmt(t?.crop_ms, " ms"),
        "Features + inference": fmt(t?.recognition_ms, " ms"),
        "Channel total": fmt(t?.total_ms, " ms"),
        Reliability: m.reliability?.gate
          ? human(m.reliability.gate) + " · gate only"
          : fmt(m.reliability),
        Contribution: fmt(m.weight),
        Error: d.errors[k],
      });
    html +=
      rows({
        "Input SHA-256": d.input_sha256[k],
        "Processed SHA-256": d.media[k]?.processed_sha256,
        State: human(m.reason || m.status),
      }) + code(d.timing[k]);
    if (d.media[k])
      html +=
        "<details><summary>Media, quality and frame details</summary>" +
        code(d.media[k]) +
        "</details>";
    if (m.temporal) html += "<b>Temporal analysis</b>" + code(m.temporal);
    for (const r of m.evidence)
      html +=
        "<details><summary>" +
        (k === "video" ? "Frame " + r.frame_index + " · " : "") +
        fmt(r.timestamp_us / 1e6, " s") +
        " · " +
        escapeText(r.prediction?.label_id || human(r.uncertainty.status)) +
        "</summary>" +
        code(r) +
        "</details>";
    html += "</details>";
  }
  modal(
    "Analysis details",
    html + "<details><summary>Full response</summary>" + code(d) + "</details>",
  );
}
function historyTable() {
  if (!$("records")) return;
  const list = page === "history" ? history : history.slice(0, 4);
  set(
    "records",
    list.length
      ? list
          .map(
            (d, i) =>
              '<button class="record" id="record' +
              i +
              '"><span>' +
              new Date(d.estimate.timestamp).toLocaleTimeString() +
              "<small>" +
              d.id.slice(0, 10) +
              "</small></span><span>" +
              d.requested.map((k) => titles[k]).join(" + ") +
              "<small>" +
              human(d.estimate.status) +
              "</small></span><span>" +
              escapeText(human(summary(d).category)) +
              "<small>" +
              escapeText(shortModels(d)) +
              "</small></span><span>" +
              fmt(d.backend_ms, " ms") +
              "</span>" +
              icon("next") +
              "</button>",
          )
          .join("")
      : '<p class="pad small">' +
          (remember
            ? "No analyses yet. Results will appear here for this session."
            : "Session history is disabled.") +
          "</p>",
  );
  list.forEach((d, i) => listen("record" + i, () => inspect(d)));
}
function auxiliaries() {
  return (
    '<section class="card metrics">' +
    bar(
      "Performance",
      "chart",
      '<button id="allMetrics" class="small">View diagnostics →</button>',
    ) +
    '<div class="metricGrid" id="metricGrid"></div></section>' +
    historyCard()
  );
}
function historyCard() {
  return (
    '<section class="card history">' +
    bar(
      page === "history" ? "Session history" : "Recent analyses",
      "history",
      '<button class="small" id="clearHistory">Clear history</button>',
    ) +
    '<div id="records"></div></section>'
  );
}

const formats = {
  vision: "png jpg jpeg webp bmp",
  audio: "wav flac",
  video: "mp4 webm",
};
const parts = () =>
  page === "live" ? ["vision"] : kinds.filter((k) => enabled[k]);
const ready = (k) =>
  health?.models[k === "audio" ? "audio" : "vision"]?.loaded &&
  (k === "audio" ||
    health?.mode !== "EXPERIMENTAL_CUES" ||
    health?.models.detector.loaded);
function controls() {
  return (
    '<div class="controls">' +
    (page === "live"
      ? '<div class="seg"><button id="manual">Manual</button><button id="continuous">Continuous</button></div><select aria-label="Interval after request" id="interval">' +
        [250, 500, 1000, 2000, 5000]
          .map(
            (i) =>
              '<option value="' +
              i +
              '" ' +
              (i === interval ? "selected" : "") +
              ">" +
              i +
              " ms</option>",
          )
          .join("") +
        "</select>"
      : "") +
    btn(
      "run",
      page === "video" ? "Start analysis" : "Run inference",
      "play",
      "primary right",
    ) +
    btn("hold", "Pause analysis", "pause") +
    btn("cancel", "Cancel", "stop", "danger") +
    '</div><div class="progress" hidden id="prog"><span id="progressText"></span><progress max="1" id="progress"></progress></div>'
  );
}
function cameraUI() {
  return (
    bar("Camera feed", "camera", tag("camState", "Offline")) +
    '<div class="pad"><div class="feed"><video id="webcam" muted playsinline hidden></video><canvas id="still" hidden></canvas><div id="emptyCam" class="emptyCam"><div class="corners"></div><div class="camIcon">' +
    icon("camera") +
    "</div><h3>Camera is off</h3><p>Allow camera access to preview locally. Use only media you have permission to process.</p>" +
    btn("startCam", "Start camera", "camera", "primary") +
    '</div></div><div class="toolbar"><select id="device" aria-label="Camera"><option value="">Default camera</option></select>' +
    btn("pauseCam", "Pause", "pause") +
    btn("snap", "Capture frame", "snap") +
    btn("stopCam", "Stop camera", "stop", "danger") +
    '</div><p id="camInfo"></p></div>'
  );
}
function upload(k) {
  const tag = k === "vision" ? "img" : k;
  return (
    '<div class="upload"><label><input type="checkbox" id="enable-' +
    k +
    '" ' +
    (enabled[k] ? "checked" : "") +
    " " +
    (page === "multi" ? "" : "hidden") +
    ">" +
    titles[k] +
    '</label><div id="zone-' +
    k +
    '"><input id="file-' +
    k +
    '" type="file" accept=".' +
    formats[k].split(" ").join(",.") +
    '" hidden><button class="drop" id="drop-' +
    k +
    '">' +
    icon("upload") +
    "<strong>Choose or drop " +
    titles[k].toLowerCase() +
    "</strong>" +
    formats[k].toUpperCase().replaceAll(" ", " · ") +
    " · 16 MiB total</button><" +
    tag +
    ' id="media-' +
    k +
    '" ' +
    (tag === "img" ? 'alt="Selected image"' : "controls playsinline") +
    " hidden></" +
    tag +
    '><p class="small" id="meta-' +
    k +
    '"></p><div class="toolbar">' +
    (k === "audio"
      ? btn("record", "Start recording", "mic") +
        btn("endRec", "Stop recording", "stop", "danger") +
        btn("discardRec", "Cancel recording", "x")
      : "") +
    btn("clear-" + k, "Clear", "x") +
    "</div>" +
    (k === "audio"
      ? '<p class="small">Allow microphone access for authorized audio only. Local mono recording stops after 4 seconds.</p>'
      : "") +
    "</div></div>"
  );
}
function updateControls() {
  if (!$("run")) return;
  const keys = parts(),
    busy = !!active || continuous,
    live = page === "live",
    auto = mode === "continuous";
  const disable = (id, v) => {
    if ($(id)) $(id).disabled = !!v;
  };
  show("run", !busy);
  if (health?.mode === "SIGNAL_ANALYSIS" && page !== "video")
    set("run", icon("play") + "Analyze input");
  show("cancel", busy);
  show("hold", active?.video);
  disable("sample", busy || mic || pendingDevice);
  disable(
    "run",
    !online ||
      busy ||
      mic ||
      pendingDevice ||
      !keys.length ||
      (health?.mode === "FIXTURE_TEST" && !keys.some(ready)) ||
      (live ? (auto ? !cam || paused : !capture) : keys.some((k) => !files[k])),
  );
  text(
    "indicator",
    !online
      ? "Waiting for local backend"
      : !keys.length
        ? "Enable at least one input"
        : health?.mode === "SIGNAL_ANALYSIS"
          ? "Model unavailable. You can inspect local signal quality and preprocessing. No expression prediction will be made."
          : keys.some((k) => !ready(k))
            ? "Model unavailable for " +
              keys
                .filter((k) => !ready(k))
                .map((k) => titles[k])
                .join(", ") +
              ". Open Model Information for missing files. Install approved weights and restart the server."
            : "",
  );
  show("indicator", !!$("indicator").textContent);
  if (live) {
    for (const m of ["manual", "continuous"]) {
      $(m).classList.toggle("on", m === mode);
      disable(m, busy);
    }
    show("interval", auto);
    disable("interval", busy);
    show("startCam", !pendingDevice);
    show("stopCam", cam || pendingDevice);
    disable("device", pendingDevice || busy || $("device").options.length < 2);
    disable("snap", !cam || busy || auto);
    disable("pauseCam", !cam || busy);
    set("pauseCam", paused ? icon("play") + "Resume" : icon("pause") + "Pause");
    text(
      "camState",
      pendingDevice
        ? "Connecting"
        : cam
          ? paused
            ? "Paused"
            : "Live"
          : "Offline",
    );
    $("camState").className = "tag" + (cam && !paused ? " good" : "");
    show("emptyCam", !cam);
    show("webcam", cam && !capture);
    show("still", !!capture);
  } else {
    for (const k of kinds) {
      disable("enable-" + k, busy || mic || pendingDevice);
      show("zone-" + k, enabled[k]);
      show("clear-" + k, !!urls[k]);
      disable("clear-" + k, busy);
      show("drop-" + k, !urls[k] && (!mic || k !== "audio"));
      disable("drop-" + k, busy || mic || pendingDevice);
    }
    show("startStream", !mic?.live);
    show("stopStream", mic?.live);
    disable("startStream", !online || busy || mic || pendingDevice);
    disable("micDevice", busy || mic || pendingDevice);
    if (mic?.live) show("run", false);
    show("record", !mic);
    disable("record", busy || pendingDevice);
    show("endRec", !!mic && !!mic.data);
    show("discardRec", !!mic && !mic.live);
    audioStatus();
  }
}
function resetResult() {
  selectObservation(null);
  latest = null;
  warn();
  answer();
  metrics();
  show("prog", false);
}
function clear(k) {
  if (urls[k]) URL.revokeObjectURL(urls[k]);
  delete urls[k];
  delete files[k];
  const el = $("media-" + k);
  if (el) {
    el.onload = el.onloadedmetadata = el.onerror = null;
    el.hidden = true;
    el.removeAttribute("src");
    el.load?.();
  }
  text("meta-" + k, "");
  resetResult();
  updateControls();
}
function attach(k, f) {
  if (active || !enabled[k] || !f || (mic && k === "audio")) return;
  clear(k);
  if (
    !formats[k].split(" ").includes(f.name.split(".").pop().toLowerCase()) ||
    !f.size
  )
    return warn(explain(k === "audio" ? "INVALID_AUDIO" : "ERS_006"));
  if (f.size > 16777216) return warn(explain("SIZE"));
  const el = $("media-" + k),
    url = (urls[k] = URL.createObjectURL(f));
  const fail = () => {
    if (urls[k] === url) {
      clear(k);
      warn(
        k === "audio"
          ? explain("INVALID_AUDIO")
          : "Unreadable or unsupported media. Use a browser-compatible file within the duration limits and retry.",
      );
    }
  };
  el.onerror = fail;
  el[k === "vision" ? "onload" : "onloadedmetadata"] = () => {
    if (urls[k] !== url) return;
    if (
      k !== "vision" &&
      (!Number.isFinite(el.duration) ||
        el.duration <= 0 ||
        el.duration > (k === "audio" ? 4 : 60))
    )
      return fail();
    text(
      "meta-" + k,
      f.name +
        " · " +
        (k === "vision"
          ? el.naturalWidth + " × " + el.naturalHeight
          : fmt(el.duration, " s")),
    );
    files[k] = f;
    updateControls();
  };
  el.hidden = false;
  el.src = url;
  updateControls();
}
function stopTracks(stream) {
  stream?.getTracks().forEach((t) => t.stop());
}
function stopCamera() {
  epoch++;
  pendingDevice = false;
  cancel();
  stopTracks(cam);
  cam = null;
  paused = false;
  capture = null;
  if ($("webcam")) {
    $("webcam").srcObject = null;
    $("still").width = 0;
    text("camInfo", "");
  }
  resetResult();
  updateControls();
}
async function permissionDenied(name) {
  try {
    const permission = await navigator.permissions.query({
      name: name.toLowerCase(),
    });
    return permission.state === "denied";
  } catch {
    // Unsupported permission queries fall through to the real device request.
    return false;
  }
}
async function deviceError(e, name) {
  const token = epoch;
  const denied = e.name === "NotAllowedError" || (await permissionDenied(name));
  if (token !== epoch || pendingDevice) return;
  if (name === "Microphone") {
    microphonePermission = denied ? "Denied" : "Unavailable";
    microphoneState = "Stopped";
    audioStatus();
  }
  warn(
    (denied
      ? name + " permission denied. Allow access in site settings."
      : name + " unavailable. Check your device, browser and permissions.") +
      " Then retry.",
  );
}
async function startCamera() {
  const id = $("device").value;
  stopCamera();
  const token = epoch;
  pendingDevice = true;
  updateControls();
  try {
    if (await permissionDenied("Camera"))
      throw new DOMException("Denied", "NotAllowedError");
    if (epoch !== token) return;
    const stream = await navigator.mediaDevices.getUserMedia({
      video: {
        deviceId: id ? { exact: id } : undefined,
        width: { ideal: 960 },
      },
      audio: false,
    });
    if (epoch !== token) return stopTracks(stream);
    cam = stream;
    const video = $("webcam"),
      track = cam.getVideoTracks()[0];
    track.onended = () => {
      if (cam === stream) {
        stopCamera();
        warn("Camera disconnected. Reconnect and retry.");
      }
    };
    video.srcObject = stream;
    await video.play();
    if (epoch !== token) return;
    pendingDevice = false;
    updateControls();
    const settings = track.getSettings();
    text(
      "camInfo",
      video.videoWidth +
        " × " +
        video.videoHeight +
        " · " +
        fmt(settings.frameRate, " fps") +
        " · Track settings",
    );
    const devices = await navigator.mediaDevices
      .enumerateDevices()
      .catch(() => []);
    if (epoch !== token) return;
    const select = $("device");
    select.replaceChildren(new Option("Default camera", ""));
    for (const d of devices.filter((d) => d.kind === "videoinput"))
      select.add(
        new Option(
          d.label || "Camera",
          d.deviceId,
          false,
          d.deviceId === settings.deviceId,
        ),
      );
  } catch (e) {
    if (epoch === token) {
      stopCamera();
      deviceError(e, "Camera");
    }
  } finally {
    if (epoch === token) {
      pendingDevice = false;
      updateControls();
    }
  }
}
function togglePause() {
  paused = !paused;
  capture = null;
  $("still").width = 0;
  const v = $("webcam");
  if (paused) v.pause();
  else
    v.play().catch(() => {
      if (v.srcObject) stopCamera();
    });
  resetResult();
  updateControls();
}
async function grab() {
  const v = $("webcam"),
    c = $("still");
  const scale = Math.min(1, 960 / Math.max(v.videoWidth, v.videoHeight));
  c.width = Math.round(v.videoWidth * scale);
  c.height = Math.round(v.videoHeight * scale);
  c.getContext("2d").drawImage(v, 0, 0, c.width, c.height);
  const us = Math.round(performance.now() * 1000);
  const blob = await new Promise((resolve) => c.toBlob(resolve, "image/png"));
  if (!blob) throw Error("ERS_001");
  return { blob, us };
}
function wave(samples, rate) {
  const buf = new ArrayBuffer(44 + samples.length * 2),
    v = new DataView(buf);
  for (const [offset, s] of [
    [0, "RIFF"],
    [8, "WAVEfmt "],
    [36, "data"],
  ])
    Array.from(s).forEach((c, i) => v.setUint8(offset + i, c.charCodeAt(0)));
  for (const [i, n] of [
    [4, buf.byteLength - 8],
    [16, 16],
    [24, rate],
    [28, rate * 2],
    [40, buf.byteLength - 44],
  ])
    v.setUint32(i, n, true);
  for (const [i, n] of [
    [20, 1],
    [22, 1],
    [32, 2],
    [34, 16],
  ])
    v.setUint16(i, n, true);
  samples.forEach((x, i) =>
    v.setInt16(44 + 2 * i, Math.min(1, Math.max(-1, x)) * 32767, true),
  );
  return new File([buf], "recording.wav", { type: "audio/wav" });
}
const requestId = () => crypto.randomUUID().replaceAll("-", "");
function closeStream(token) {
  if (token)
    api("stream/stop", {
      id: requestId(),
      body: "",
      headers: { "X-ERS-Stream": token },
    }).catch(() => {
      /* Idle capabilities expire on the host. */
    });
}
function endRecording(save) {
  const job = mic;
  if (!job) return;
  mic = null;
  pendingDevice = false;
  clearTimeout(job.timer);
  job.pending?.abort();
  closeStream(job.token);
  job.windows?.clear();
  microphoneState = job.live || (save && job.length) ? "Stopped" : "Discarded";
  text("meta-audio", "");
  if (job.node) {
    job.node.port.onmessage = null;
    job.node.disconnect();
    job.node.port.close();
  }
  job.source?.disconnect();
  stopTracks(job.stream);
  job.ctx?.close().catch(() => {});
  if (job.live) {
    text("streamStatus", "Stopped");
    text("speech", "—");
    text("trend", "—");
    resetResult();
  } else if (save && job.length)
    attach("audio", wave(job.data.subarray(0, job.length), job.ctx.sampleRate));
  else if (save) warn("No audio captured. Retry recording.");
  job.data?.fill(0);
  updateControls();
}
async function devices() {
  const select = $("micDevice");
  if (!select || !navigator.mediaDevices?.enumerateDevices) return;
  try {
    const inputs = (await navigator.mediaDevices.enumerateDevices()).filter(
      (d) => d.kind === "audioinput" && d.deviceId,
    );
    if (select !== $("micDevice")) return;
    const selected = select.value;
    select.replaceChildren(new Option("System default", ""));
    for (const d of inputs)
      select.add(
        new Option(d.label || "Microphone " + select.length, d.deviceId),
      );
    if (inputs.some((d) => d.deviceId === selected)) select.value = selected;
  } catch {
    /* The default input remains selectable without enumeration. */
  }
}
function showWindowStats(w) {
  text(
    "liveCounts",
    w.sent +
      " sent · " +
      w.skipped +
      " skipped · " +
      w.missed +
      " lost samples",
  );
}
function storeResult(d) {
  latest = d;
  answer();
  metrics();
  if (remember) {
    history.unshift(d);
    history = history.slice(0, 30);
    historyTable();
  }
}
async function submitWindow(job, samples, us) {
  const id = requestId();
  const ctrl = (job.pending = new AbortController());
  const start = performance.now();
  const generation = job.windows.generation;
  text("streamStatus", "Analyzing · local CPU");
  try {
    const body = new Blob([wave(samples, job.ctx.sampleRate)], {
      type: "application/octet-stream",
    });
    const d = await api("stream/infer", {
      id,
      body,
      signal: ctrl.signal,
      headers: {
        "X-Parts": JSON.stringify({ audio: body.size }),
        "X-Time-Us": String(us),
        "X-ERS-Stream": job.token,
      },
    });
    if (mic !== job) return;
    if (d.media?.audio?.timestamp_us !== us) throw Error("BAD_RESPONSE");
    d.roundtrip = performance.now() - start;
    d.endToEnd = (job.ctx.currentTime - us / 1e6) * 1000;
    const w = job.windows;
    if (job.ctx.currentTime - us / 1e6 >= 4 || generation !== w.generation) {
      w.previous = null;
      w.skipped++;
      showWindowStats(w);
      resetResult();
      text("trend", "—");
      text("speech", "—");
      text("streamStatus", "Delayed result discarded");
      return;
    }
    const a = d.media.audio.acoustics;
    const trend = w.observe(d);
    d.liveWindow = { start_us: us, trend };
    text(
      "speech",
      a.usable_voice_ms +
        " ms voiced · " +
        a.trailing_voice_ms +
        " ms in latest second",
    );
    text(
      "trend",
      trend.label ? trend.state + " · " + trend.label : human(trend.state),
    );
    text(
      "streamStatus",
      "Listening · " + fmt(d.roundtrip, " ms") + " round trip",
    );
    warn();
    storeResult(d);
  } catch (e) {
    if (mic !== job) return;
    if (e.http === 429) {
      job.windows.previous = null;
      job.windows.skipped++;
      showWindowStats(job.windows);
      resetResult();
      text("trend", "—");
      text("speech", "—");
      text("streamStatus", "Worker busy · skipping window");
      return;
    }
    endRecording(false);
    warn(explain(errorCode(e)));
    poll();
  } finally {
    job.pending = null;
  }
}
async function record(live = false) {
  if (mic || active || pendingDevice || (live && !online)) return;
  clear("audio");
  const job = (mic = { length: 0, live });
  microphoneState = "Requesting access";
  pendingDevice = true;
  updateControls();
  try {
    if (await permissionDenied("Microphone"))
      throw new DOMException("Denied", "NotAllowedError");
    if (mic !== job) return;
    const deviceId = $("micDevice")?.value;
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: deviceId ? { deviceId: { exact: deviceId } } : true,
    });
    if (mic !== job) return stopTracks(stream);
    job.stream = stream;
    const track = stream.getAudioTracks()[0];
    if (!track || track.readyState !== "live") throw Error("No device");
    microphonePermission = "Granted";
    text("micName", track.label || "Default microphone");
    devices();
    track.onended = () => {
      if (mic === job) {
        endRecording(false);
        microphoneState = "Disconnected";
        audioStatus();
        devices();
        warn("Microphone disconnected. Reconnect and retry.");
      }
    };
    const ctx = (job.ctx = new AudioContext());
    await ctx.audioWorklet.addModule("/recorder.js");
    if (mic !== job) return;
    if (live) {
      text("streamStatus", "Opening local stream");
      job.opening = true;
      const reply = await api("stream/start", { body: "", id: requestId() });
      if (mic !== job) return closeStream(reply.stream);
      if (!/^[a-f0-9]{64}$/.test(reply.stream)) throw Error("BAD_RESPONSE");
      job.token = reply.stream;
      job.opening = false;
      job.windows = new Windows(ctx.sampleRate);
      text("streamStatus", "Buffering · 2 s window");
      showWindowStats(job.windows);
    } else job.data = new Float32Array(4 * ctx.sampleRate);
    const node = (job.node = new AudioWorkletNode(ctx, "recorder", {
      processorOptions: { live },
      channelCount: 1,
      channelCountMode: "explicit",
    }));
    microphoneState = live ? "Streaming" : "Recording";
    pendingDevice = false;
    updateControls();
    const stalled = () => {
      if (mic !== job) return;
      endRecording(false);
      warn("Microphone capture stalled. Check the device and restart.");
    };
    node.onprocessorerror = stalled;
    const watchdog = () => {
      clearTimeout(job.timer);
      job.timer = setTimeout(stalled, 3000);
    };
    watchdog();
    node.port.onmessage = ({ data }) => {
      if (job !== mic) return;
      node.port.postMessage(1);
      watchdog();
      if (live) {
        if (job.windows.next !== null && job.windows.next < data.start) {
          resetResult();
          text("trend", "—");
          text("speech", "—");
          text("streamStatus", "Capture gap · refilling window");
        }
        job.windows.push(data, (pcm, us) => {
          if (job.pending) {
            resetResult();
            text("trend", "—");
            text("speech", "—");
            text(
              "streamStatus",
              "Processing previous window · dropping overlap",
            );
            return false;
          }
          submitWindow(job, pcm, us);
          return true;
        });
        showWindowStats(job.windows);
        job.length += data.samples.length;
      } else {
        if (job.next !== undefined && data.start !== job.next) {
          // A device switch can interrupt Chromium's first few render quanta.
          // Discard the entire partial prefix once. Never splice across a gap.
          if (!job.restarted && job.length <= 0.15 * ctx.sampleRate) {
            job.data.fill(0);
            job.length = 0;
            job.restarted = true;
            warn(
              "Microphone stabilized. Recording restarted from the first continuous block.",
            );
          } else {
            endRecording(false);
            warn(
              `Recording interrupted at ${job.length} samples (gap ${data.start - job.next}). Close other workloads and retry.`,
            );
            return;
          }
        }
        job.next = data.start + data.samples.length;
        const chunk = data.samples.subarray(0, job.data.length - job.length);
        job.data.set(chunk, job.length);
        job.length += chunk.length;
      }
      text(
        "meta-audio",
        microphoneState +
          " · " +
          fmt(job.length / ctx.sampleRate, " s") +
          " · " +
          ctx.sampleRate +
          " Hz · mono",
      );
      if (!live && job.length === job.data.length) endRecording(true);
    };
    job.source = ctx.createMediaStreamSource(stream);
    job.source.connect(node).connect(ctx.destination);
    await ctx.resume();
  } catch (e) {
    if (mic === job) {
      endRecording(false);
      if (job.opening) warn(explain(errorCode(e)));
      else deviceError(e, "Microphone");
    }
  }
}

function cancel() {
  continuous = false;
  clearTimeout(loopTimer);
  clearInterval(progressTimer);
  const job = active;
  active = null;
  if (job) {
    job.ctrl.abort();
    api("cancel", { id: job.id, body: "" }).catch(() => {});
  }
  resetResult();
  if (job) {
    answer("Cancelled");
    warn(explain("CANCELLED"));
  }
  updateControls();
}
async function run() {
  if (active) return;
  const job = (active = {
    id: crypto.randomUUID().replaceAll("-", ""),
    ctrl: new AbortController(),
    video: parts().includes("video"),
    held: false,
  });
  const started = performance.now();
  resetResult();
  answer("Running");
  updateControls();
  if (job.video) {
    show("prog", true);
    $("progress").removeAttribute("value");
    text("progressText", "Starting analysis");
    set("hold", icon("pause") + "Pause analysis");
    progressTimer = setInterval(poll, 300);
  }
  try {
    const frame = continuous ? await grab() : capture;
    if (job !== active) return;
    const payload = parts().map((k) => [
      k,
      page === "live" ? frame.blob : files[k],
    ]);
    // File-backed Blobs can become unreadable after selection. Fail before fetch.
    const audioPart = payload.find(([name]) => name === "audio");
    if (audioPart) {
      try {
        const bytes = await audioPart[1].arrayBuffer();
        if (!bytes.byteLength || bytes.byteLength !== audioPart[1].size)
          throw Error("AUDIO_READ");
        audioPart[1] = new Blob([bytes]);
      } catch {
        throw Error("AUDIO_READ");
      }
      if (job !== active) return;
    }
    const body = new Blob(
      payload.map((p) => p[1]),
      { type: "application/octet-stream" },
    );
    if (body.size > 16777216) throw Error("SIZE");
    const headers = {
      "X-Parts": JSON.stringify(
        Object.fromEntries(payload.map(([k, f]) => [k, f.size])),
      ),
      "X-Time-Us": String(frame?.us || 0),
    };
    const sent = performance.now();
    const d = await api("infer", {
      id: job.id,
      headers,
      body,
      signal: job.ctrl.signal,
    });
    if (job !== active) return;
    if (d.id !== job.id || !d.estimate) throw Error("INTERNAL");
    d.roundtrip = performance.now() - sent;
    d.endToEnd = performance.now() - started;
    storeResult(d);
    if (job.video) {
      $("progress").value = 1;
      text(
        "progressText",
        d.media.video
          ? d.media.video.selected + " frames analyzed"
          : "Video unavailable",
      );
    }
    if (Object.keys(d.errors).length)
      warn(
        Object.entries(d.errors)
          .map(([k, v]) => titles[k] + " · " + explain(v))
          .join(" "),
      );
  } catch (e) {
    if (job !== active) return;
    continuous = false;
    resetResult();
    let code = errorCode(e);
    if (code === "TIMEOUT")
      api("cancel", { id: job.id, body: "" }).catch(() => {});
    if (code === "TRANSPORT") {
      await poll(true);
      if (active !== job) return;
      code = online ? "UPLOAD_FAILED" : connectionFailure;
    }
    answer(
      code === "BACKEND_UNAVAILABLE"
        ? "Backend unavailable"
        : code === "INVALID_AUDIO" || code === "AUDIO_READ"
          ? "Invalid audio"
          : code === "TIMEOUT"
            ? "Timeout"
            : human(e.status || "PROCESSING_ERROR"),
    );
    warn(explain(code));
  } finally {
    if (active === job) {
      active = null;
      clearInterval(progressTimer);
      updateControls();
      poll();
      if (continuous) loopTimer = setTimeout(run, interval);
    }
  }
}
async function hold() {
  const job = active;
  if (!job?.video) return;
  try {
    await api(job.held ? "resume" : "pause", { id: job.id, body: "" });
    if (active !== job) return;
    job.held = !job.held;
    set(
      "hold",
      job.held
        ? icon("play") + "Resume analysis"
        : icon("pause") + "Pause analysis",
    );
    poll();
  } catch {
    if (active === job) warn("Control unavailable. Check progress and retry.");
  }
}
function info() {
  const h = health;
  if (!h)
    return set(
      "info",
      "Backend unavailable. Start the preview server and check the connection.",
    );
  if (page === "model")
    return set(
      "info",
      Object.entries(h.models)
        .map(
          ([k, m]) =>
            "<h3>" +
            (titles[k] || "Face detector") +
            "</h3>" +
            rows({
              Identifier: m.id,
              Version: m.version,
              Activation: m.loaded
                ? "Loaded · experimental"
                : "Unavailable · " + m.error,
              Lifecycle: m.stage,
              File: m.file,
              Architecture: m.architecture,
              Taxonomy: m.labels?.join(", "),
              Input: m.input,
              Runtime: m.runtime,
              Dataset: m.dataset,
              Calibration: m.calibration,
              Scope: m.scope,
              License: m.license,
              "Artifact SHA-256": m.model_artifact_sha256,
            }),
        )
        .join(""),
    );
  let s = rows({
    Backend: human(h.state),
    SDK: h.version,
    Device: h.backend.toUpperCase(),
    "Input channels": "Image, audio, sampled video",
    "Loaded models":
      Object.values(h.models)
        .filter((m) => m.loaded)
        .map((m) => m.id)
        .join(", ") || "None",
    "Last accepted inference": h.last_success,
    "Last analysis": h.last_measurement,
    "Face detector": h.detector
      ? h.models.detector?.architecture || "OpenCV frontal cascade"
      : "Unavailable",
  });
  if (page === "diagnostics")
    s +=
      rows({
        "Active jobs": h.active,
        "Queue depth": h.queue,
        Completed: h.counts.completed,
        Cancelled: h.counts.cancelled,
        Failed: h.counts.failed,
        "Process CPU": fmt(h.cpu_percent, " %"),
        "Resident memory": fmt(h.rss_bytes / 1048576 || null, " MiB"),
        "Completed per second": fmt(h.per_second),
        Budget: fmt(h.timeout_ms, " ms"),
      }) +
      "<p>Backend process samples from psutil when installed. Throughput covers up to 60 seconds. Round trip uses the browser clock. Open a history record for SDK phase timings.</p>";
  set("info", s);
}
function bindUpload(k) {
  $("enable-" + k).onchange = (e) => {
    enabled[k] = e.target.checked;
    clear(k);
  };
  const file = $("file-" + k),
    drop = $("drop-" + k);
  drop.onclick = () => file.click();
  file.onchange = () => {
    attach(k, file.files[0]);
    file.value = "";
  };
  drop.ondragover = (e) => {
    e.preventDefault();
    drop.classList.add("over");
  };
  drop.ondragleave = () => drop.classList.remove("over");
  drop.ondrop = (e) => {
    e.preventDefault();
    drop.ondragleave();
    if (!mic && !pendingDevice && !active) attach(k, e.dataTransfer.files[0]);
  };
  listen("clear-" + k, () => clear(k));
}
function bindCamera() {
  listen("startCam", startCamera);
  listen("stopCam", stopCamera);
  $("device").onchange = () => {
    if (cam) startCamera();
  };
  $("interval").onchange = (e) => (interval = Number(e.target.value));
  listen("pauseCam", togglePause);
  listen("snap", async () => {
    if (!paused) togglePause();
    const token = epoch;
    try {
      const frame = await grab();
      if (token === epoch && paused && mode === "manual") {
        resetResult();
        capture = frame;
        updateControls();
      }
    } catch {
      if (token === epoch) warn("Capture failed. Resume preview and retry.");
    }
  });
  for (const m of ["manual", "continuous"])
    listen(m, () => {
      mode = m;
      if (paused && m === "continuous") togglePause();
      updateControls();
    });
}
function teardown() {
  epoch++;
  cancel();
  endRecording(false);
  if (page === "live") stopCamera();
  for (const k of Object.keys(urls)) clear(k);
  enabled = {};
  files = {};
  pendingDevice = false;
  $("modal").close();
  set("content", "");
}
function go(id) {
  teardown();
  page = id;
  microphoneState = "Idle";
  mode = "manual";
  document.body.classList.remove("open");
  for (const key of Object.keys(pages))
    $("nav-" + key).classList.toggle("active", key === id);
  const [title, ic, sub] = pages[id];
  text("title", title);
  text("subtitle", sub);
  warn();
  show("sample", ["live", "vision", "audio", "multi"].includes(page));
  const card = (content) =>
    '<section class="card">' +
    bar(title, ic) +
    '<div class="pad">' +
    content +
    "</div></section>";
  const notice =
    '<div class="note">Use authorized inputs only. The local detector locates frontal face candidates. Expression and vocal cue models require separate qualification.</div>';
  if (["overview", "model", "diagnostics"].includes(page)) {
    set(
      "workspace",
      card(
        notice +
          '<div id="info"></div>' +
          (id === "diagnostics"
            ? btn("doctor", "SDK diagnostics", "code")
            : "") +
          (id === "overview"
            ? '<div class="links">' +
              ["live", ...kinds, "multi"]
                .map((k) => btn("link" + k, pages[k][0], pages[k][1]))
                .join("") +
              "</div>"
            : ""),
      ),
    );
    info();
    for (const k of ["live", ...kinds, "multi"])
      listen("link" + k, () => go(k));
    listen("doctor", async () => {
      try {
        const d = await api("diagnostics");
        if (page === "diagnostics") modal("Startup diagnostics", code(d));
      } catch (e) {
        if (errorCode(e) === "TRANSPORT") await poll(true);
        warn(
          explain(
            errorCode(e) === "TRANSPORT"
              ? connectionFailure || "UPLOAD_FAILED"
              : errorCode(e),
          ),
        );
      }
    });
  } else if (page === "settings") {
    set(
      "workspace",
      card(
        '<div class="settings"><label><input type="checkbox" id="remember" ' +
          (remember ? "checked" : "") +
          "> Keep last 30 results in tab memory</label><p>Disabling history clears saved results. Switching workspaces discards all input media. Hiding the page releases devices and cancels processing.</p></div>",
      ),
    );
    $("remember").onchange = (e) => {
      remember = e.target.checked;
      if (!remember) history = [];
    };
  } else if (page === "history") set("workspace", historyCard());
  else {
    const list = id === "multi" ? kinds : id === "live" ? [] : [id];
    for (const k of list) enabled[k] = id !== "multi" || k !== "video";
    const input =
      id === "live"
        ? cameraUI()
        : bar("Input media", ic) +
          '<div class="pad ' +
          id +
          '">' +
          (id === "multi"
            ? "<p>Enable aligned inputs starting at the same time. Missing inputs are excluded.</p>"
            : "") +
          (list.includes("video")
            ? '<p class="small">Video up to 60 s and 1,800 frames. Audio tracks are ignored.</p>'
            : "") +
          (list.includes("audio") ? audioPanel() : "") +
          list.map(upload).join("") +
          "</div>";
    set(
      "workspace",
      '<div class="grid"><section class="card">' +
        input +
        controls() +
        '<div id="indicator" hidden></div></section>' +
        resultCard() +
        "</div>" +
        auxiliaries(),
    );
    setupOverlay();
    selectObservation(null);
    listen("chooseMemory", () => selectObservation(latest));
    listen("dismissMemory", () => selectObservation(null));
    listen("saveMemory", saveObservation);
    if (id === "live") bindCamera();
    list.forEach(bindUpload);
    listen("record", () => record(false));
    listen("startStream", () => record(true));
    listen("stopStream", () => endRecording(false));
    devices();
    listen("discardRec", () => endRecording(false));
    listen("retryConnection", () => poll(true));
    listen("endRec", () => endRecording(true));
    listen("run", () => {
      continuous = page === "live" && mode === "continuous";
      run();
    });
    listen("cancel", cancel);
    listen("hold", hold);
    answer();
    metrics();
    updateControls();
  }
  historyTable();
  listen("allMetrics", () => go("diagnostics"));
  listen("clearHistory", () => {
    history = [];
    historyTable();
    set("content", "");
  });
  scrollTo(0, 0);
}
listen("sample", () => {
  go(page === "live" ? "vision" : page);
  const token = epoch;
  if (enabled.audio)
    attach(
      "audio",
      wave(
        Float32Array.from({ length: 16000 }, (_, i) => {
          const t = i / 16000;
          return 0.4 * Math.sin(2 * Math.PI * (350 * t + 400 * t * t));
        }),
        16000,
      ),
    );
  if (enabled.vision) {
    const c = document.createElement("canvas");
    c.width = c.height = 48;
    const g = c.getContext("2d");
    for (let x = -24; x < 24; x++)
      for (let y = -24; y < 24; y++) {
        g.fillStyle =
          (Math.abs(x) < 13 && Math.abs(y - 8 + 0.05 * (x * x - 60)) < 2) ||
          (Math.abs(Math.abs(x) - 8) < 3 && Math.abs(y + 9) < 3)
            ? "#292929"
            : "#c9c9c9";
        g.fillRect(x + 24, y + 24, 1, 1);
      }
    c.toBlob((b) => {
      if (token === epoch && b)
        attach("vision", new File([b], "icon.png", { type: "image/png" }));
    });
  }
});
window.addEventListener("pagehide", () => {
  history = [];
  teardown();
  historyTable();
});
window.addEventListener("pageshow", (e) => {
  if (e.persisted) go(page);
});
navigator.mediaDevices?.addEventListener?.("devicechange", devices);
document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    if (page === "live") stopCamera();
    else {
      endRecording(false);
      if (active) cancel();
      for (const k of ["audio", "video"]) $("media-" + k)?.pause();
    }
  }
});
go(location.hash === "#audio" ? "audio" : "live");
poll();
setInterval(poll, 2000);
