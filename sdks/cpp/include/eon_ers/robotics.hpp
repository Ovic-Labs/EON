#pragma once
#include "sdk.hpp"
#include <atomic>
namespace eon::ers::robotics {
// One perception worker consumes events. Never call inference on a control
// loop.
struct Reading {
  std::int64_t capture_us;
  multimodal::Estimate estimate;
};
class Adapter final {
  multimodal::Session session_;
  std::atomic<bool> active_{true};

public:
  explicit Adapter(multimodal::Options opts = {}) : session_(std::move(opts)) {}
  bool active() const noexcept { return active_.load(); }
  void submit(const Observation &v) { session_.submit(v); }
  std::optional<Reading> poll() {
    auto result = session_.next();
    if (!result)
      return {};
    std::int64_t latest = 0;
    for (const auto &ch : result->modalities)
      for (const auto &row : ch.evidence)
        latest = std::max(latest, row.result.timestamp_us);
    return Reading{latest, std::move(*result)};
  }
  void cancel() {
    session_.cancel();
    active_.store(false);
  }
};
} // namespace eon::ers::robotics
