#pragma once
#include "network.hpp"
#include <chrono>
#include <deque>
#include <mutex>
#include <numeric>
namespace eon::ers::multimodal {
using Scores = std::array<double, 3>;
enum class Kind { vision, audio, video };
struct Observation {
  Kind kind;
  Identity identity;
  Classification result;
};
struct Options {
  std::string strategy = "full";
  double quality = .2, entropy = .95, conflict = .5;
  std::int64_t tolerance_us = 250000, period_us = 100000, window_us = 2000000;
  size_t frames = 64, capacity = 4;
  int timeout_ms = 30000;
  void validate() const {
    const std::array<std::string, 6> strategies = {
        "late", "reliability", "uncertainty", "temporal", "missing", "full"};
    if (std::find(strategies.begin(), strategies.end(), strategy) ==
            strategies.end() ||
        !(quality > 0 && quality <= 1 && entropy > 0 && entropy <= 1 &&
          conflict > 0 && conflict <= 1 && period_us >= 1000 &&
          window_us >= period_us && window_us <= 60000000 &&
          tolerance_us >= 0 && tolerance_us <= 60000000 && frames >= 1 &&
          frames <= 1024 && capacity >= 1 && capacity <= 64 &&
          timeout_ms >= 1 && timeout_ms <= 600000))
      throw ConfigurationError("Invalid fusion options");
  }
};
struct Channel {
  std::string status = "UNAVAILABLE";
  std::optional<double> reliability, entropy, stability;
  std::int64_t first = 0, last = 0, missing = 0;
  Scores mean{};
  std::vector<Observation> evidence;
};
struct Estimate {
  std::string schema_version = "1.0", status = "FAILED",
              category = "INSUFFICIENT_EVIDENCE",
              conflict = "INSUFFICIENT_INFORMATION", strategy;
  bool probabilities_validated = false;
  std::optional<double> distance;
  std::optional<Scores> scores;
  Scores weights{};
  std::array<Channel, 3> modalities;
};
inline void require(bool b) {
  if (!b)
    throw InvalidInputError("Invalid multimodal observation");
}
inline std::optional<Scores> normalize(const Observation &v) {
  bool audio = v.kind == Kind::audio;
  const auto &m = v.identity;
  const auto &r = v.result;
  std::string base = audio ? "audio" : "vision";
  require(static_cast<size_t>(v.kind) < 3 && m.modality == base &&
          m.model_id == "ers-" + base + "-synthetic" &&
          m.model_version == "0.1.0" && m.scope == "synthetic" &&
          m.sha256 == (audio ? "f3bcea263647cb00a3ba3b291d5e25180a4ef5ed6d96d54"
                               "757b82357d86dbdf4"
                             : "ff4d93723e592826dc54e8f8291fe39ee4a052a5b8403cc"
                               "0617f7aa0ced1982e") &&
          m.labels == (audio ? std::vector<std::string>{"tone_down",
                                                        "tone_level", "tone_up"}
                             : std::vector<std::string>{"icon_up", "icon_flat",
                                                        "icon_down"}));
  require(r.timestamp_us >= 0 && r.timestamp_us <= 9007199254740991LL &&
          r.input_quality >= 0 && r.input_quality <= 1);
  if (r.status == "insufficient_evidence") {
    require(!r.confidence && !r.entropy && !r.label_id &&
            r.probabilities.empty());
    return {};
  }
  require(r.probabilities.size() == 3);
  Scores p{};
  double h = 0;
  for (size_t i = 0; i < 3; ++i) {
    double x = r.probabilities[i];
    require(x >= 0 && x <= 1);
    if (x > 0)
      h -= x * std::log(x);
    p[i] = x;
  }
  auto top = std::max_element(p.begin(), p.end());
  require(std::abs(std::accumulate(p.begin(), p.end(), 0.) - 1) < 1e-9 &&
          r.entropy && *r.entropy >= 0 && *r.entropy <= 1 &&
          std::abs(h / std::log(3.) - *r.entropy) < 1e-8 && r.confidence &&
          std::abs(*top - *r.confidence) < 1e-9);
  if (r.status != "accepted") {
    require((r.status == "unknown" || r.status == "ambiguous") && !r.label_id);
    return {};
  }
  auto sorted = p;
  std::sort(sorted.begin(), sorted.end());
  require(r.label_id == m.labels[top - p.begin()] && r.input_quality >= .15 &&
          *top >= (audio ? .95 : .6724688569243401) &&
          sorted[2] - sorted[1] >= .3);
  if (audio)
    std::reverse(p.begin(), p.end());
  return p;
}
inline double variation(const Scores &a, const Scores &b) {
  double d = 0;
  for (size_t i = 0; i < 3; ++i)
    d += std::abs(a[i] - b[i]);
  return d / 2;
}
inline auto best(const Scores &p) {
  return std::max_element(p.begin(), p.end()) - p.begin();
}
inline double assess(Channel &ch, const Options &o) {
  auto &rows = ch.evidence;
  if (rows.empty())
    return 0;
  require(rows.size() <= o.frames);
  std::int64_t previous = -1;
  for (const auto &v : rows) {
    require(v.result.timestamp_us > previous);
    previous = v.result.timestamp_us;
    normalize(v);
  }
  auto cutoff = previous - o.window_us;
  std::erase_if(rows,
                [&](const auto &v) { return v.result.timestamp_us < cutoff; });
  double q = 0, h = 0, delta = 0, n = 0;
  Scores prev{};
  previous = -1;
  for (const auto &v : rows) {
    const auto &r = v.result;
    if (previous >= 0)
      ch.missing += std::max<std::int64_t>(
          0, (r.timestamp_us - previous + o.period_us / 2) / o.period_us - 1);
    previous = r.timestamp_us;
    auto p = normalize(v);
    if (!p || r.input_quality < o.quality || *r.entropy > o.entropy)
      continue;
    if (n == 0)
      ch.first = r.timestamp_us;
    else
      delta += variation(*p, prev);
    ch.last = r.timestamp_us;
    prev = *p;
    for (size_t i = 0; i < 3; ++i)
      ch.mean[i] += prev[i];
    q += r.input_quality;
    h += *r.entropy;
    ++n;
  }
  if (!n) {
    ch.status = "INSUFFICIENT_EVIDENCE";
    return 0;
  }
  for (auto &x : ch.mean)
    x /= n;
  ch.entropy = h / n;
  ch.reliability = q / (rows.size() + ch.missing);
  ch.status = n < rows.size() + ch.missing || q / n < .5 ? "DEGRADED"
                                                         : "MODEL_UNVALIDATED";
  if (n > 1)
    ch.stability = 1 - delta / (n - 1);
  double w = o.strategy == "late" ? 1 : *ch.reliability;
  if (o.strategy == "full" || o.strategy == "uncertainty")
    w *= 1 - *ch.entropy;
  if (o.strategy == "full" || o.strategy == "temporal")
    w *= ch.stability.value_or(1);
  return w > 1e-12 ? w : 0;
}
inline Estimate analyze(std::span<const Observation> input,
                        const Options &o = {}) {
  o.validate();
  require(input.size() <= o.frames + 2);
  Estimate e;
  e.strategy = o.strategy;
  for (const auto &v : input) {
    auto i = static_cast<size_t>(v.kind);
    require(i < 3);
    auto &channel = e.modalities[i];
    if (channel.status == "INVALID")
      continue;
    try {
      normalize(v);
      channel.evidence.push_back(v);
    } catch (const InvalidInputError &) {
      channel.evidence.clear();
      channel.status = "INVALID";
    }
  }
  auto &w = e.weights;
  std::int64_t anchor = 0;
  bool evidence = false;
  for (size_t i = 0; i < 3; ++i) {
    auto &ch = e.modalities[i];
    try {
      require(i == 2 || ch.evidence.size() <= 1);
      w[i] = assess(ch, o);
      if (!ch.evidence.empty())
        anchor = std::max(anchor, ch.reliability
                                      ? ch.first
                                      : ch.evidence.back().result.timestamp_us);
      if (!ch.evidence.empty())
        evidence = true;
    } catch (const InvalidInputError &) {
      ch = Channel{};
      ch.status = "INVALID";
    }
  }
  if (evidence)
    e.status = "PARTIALLY_COMPLETED";
  for (size_t i = 0; i < 3; ++i)
    if (e.modalities[i].reliability &&
        e.modalities[i].last + o.tolerance_us < anchor) {
      w[i] = 0;
      e.modalities[i].status = "MISALIGNED";
      e.conflict = "UNASSESSABLE";
    }
  if ((o.strategy == "full" || o.strategy == "missing") && w[0] && w[2]) {
    w[0] /= 2;
    w[2] /= 2;
  }
  double sum = std::accumulate(w.begin(), w.end(), 0.);
  if (!sum)
    return e;
  if (w[0] && w[1] && w[2])
    e.status = "COMPLETED";
  bool different = false;
  Scores p{};
  for (size_t i = 0; i < 3; ++i)
    if (w[i]) {
      w[i] /= sum;
      const auto &a = e.modalities[i].mean;
      for (size_t j = 0; j < 3; ++j)
        p[j] += a[j] * w[i];
      for (size_t j = 0; j < i; ++j)
        if (w[j]) {
          const auto &b = e.modalities[j].mean;
          e.distance = std::max(e.distance.value_or(0), variation(a, b));
          different |= best(a) != best(b);
        }
    }
  if (e.distance)
    e.conflict = *e.distance >= o.conflict ? "SIGNIFICANT_DISAGREEMENT"
                 : different || *e.distance >= o.conflict / 2
                     ? "MINOR_DISAGREEMENT"
                     : "NO_CONFLICT_DETECTED";
  e.scores = p;
  e.category =
      std::array{"fixture_up", "fixture_level", "fixture_down"}[best(p)];
  std::sort(p.begin(), p.end());
  if (e.conflict == "SIGNIFICANT_DISAGREEMENT" || p[2] - p[1] < .05)
    e.category = "AMBIGUOUS_MULTIMODAL_EVIDENCE";
  return e;
}

class Session {
  using Clock = std::chrono::steady_clock;
  std::mutex mutex_;
  Options options_;
  std::deque<std::pair<Observation, Clock::time_point>> pending_;
  std::vector<Observation> history_;
  std::array<std::int64_t, 3> last_{-1, -1, -1};
  bool closed_ = false;

public:
  explicit Session(Options o = {}) : options_(std::move(o)) {
    options_.validate();
  }
  void submit(const Observation &v) {
    std::scoped_lock lock(mutex_);
    if (closed_)
      throw RuntimeError("Session closed");
    if (pending_.size() >= options_.capacity)
      throw ResourceError("Queue full");
    normalize(v);
    auto i = static_cast<size_t>(v.kind);
    require(v.result.timestamp_us > last_[i]);
    pending_.emplace_back(v, Clock::now());
    last_[i] = v.result.timestamp_us;
  }
  std::optional<Estimate> next() {
    std::scoped_lock lock(mutex_);
    if (pending_.empty())
      return {};
    auto [v, t] = std::move(pending_.front());
    pending_.pop_front();
    auto deadline = t + std::chrono::milliseconds(options_.timeout_ms);
    if (Clock::now() >= deadline)
      throw ResourceError("Queue timeout");
    auto next_history = history_;
    std::erase_if(next_history, [&](const auto &r) {
      return v.kind == r.kind &&
             (v.kind != Kind::video ||
              r.result.timestamp_us <
                  v.result.timestamp_us - options_.window_us);
    });
    if (v.kind == Kind::video &&
        static_cast<size_t>(std::count_if(
            next_history.begin(), next_history.end(), [](const auto &r) {
              return r.kind == Kind::video;
            })) >= options_.frames)
      next_history.erase(
          std::find_if(next_history.begin(), next_history.end(),
                       [](const auto &r) { return r.kind == Kind::video; }));
    next_history.push_back(std::move(v));
    auto result = analyze(next_history, options_);
    if (Clock::now() >= deadline)
      throw ResourceError("Processing timeout");
    history_.swap(next_history);
    return result;
  }
  size_t queue_depth() {
    std::scoped_lock lock(mutex_);
    return pending_.size();
  }
  void cancel() {
    std::scoped_lock lock(mutex_);
    closed_ = true;
    pending_.clear();
    history_.clear();
  }
};
} // namespace eon::ers::multimodal
