#pragma once
#include "multimodal.hpp"
#include <functional>
#include <iomanip>
#include <memory>
#include <stop_token>
namespace eon::ers {
using multimodal::Kind;
using multimodal::Observation;
struct Grid {
  Kind modality;
  std::span<const double> features;
  double quality;
  std::int64_t timestamp_us;
};
struct BatchItem {
  size_t index;
  std::optional<Observation> value;
  std::string error;
};
class Client final {
  ERS runtime_;
  std::array<std::unique_ptr<Network>, 2> models_;
  static size_t slot(Kind k) {
    if (static_cast<size_t>(k) > 2)
      throw InvalidInputError("Invalid channel");
    return k == Kind::audio ? 1 : 0;
  }
  void ready() const {
    if (runtime_.state() != State::READY)
      throw RuntimeError("Client closed");
  }

public:
  explicit Client(const ERSConfig &cfg = {}) : runtime_(cfg) {}
  void close() noexcept {
    for (auto &n : models_)
      n.reset();
    runtime_.close();
  }
  ~Client() { close(); }
  void load_model(Kind k, const std::string &path, const std::string &pin,
                  bool experimental = false) {
    ready();
    auto index = slot(k);
    auto n = std::make_unique<Network>(path, pin, experimental);
    if (n->metadata().modality != (index ? "audio" : "vision"))
      throw ModelUnavailableError("Wrong modality");
    models_[index] = std::move(n);
  }
  bool inference_ready(Kind k) const {
    return runtime_.state() == State::READY && models_[slot(k)] != nullptr;
  }
  void unload_model(Kind k) {
    ready();
    models_[slot(k)].reset();
  }
  std::vector<Identity> loaded_models() const {
    ready();
    std::vector<Identity> out;
    for (auto &n : models_)
      if (n)
        out.push_back(n->metadata());
    return out;
  }
  std::string health_json() const {
    std::ostringstream out;
    out << R"({"schema_version":"1.0.0","sdk_version":")" << version
        << R"(","state":")"
        << state_names[static_cast<unsigned>(runtime_.state())]
        << R"(","backend":"cpu","prepared":true,"media":false,"streaming":true,"production_qualified":false,"loaded":[)";
    if (models_[1])
      out << "\"audio\"";
    if (models_[1] && models_[0])
      out << ",";
    if (models_[0])
      out << "\"vision\"";
    out << "]}";
    return out.str();
  }
  Observation analyze(const Grid &g) const {
    ready();
    auto &n = models_[slot(g.modality)];
    if (!n)
      throw ModelUnavailableError("Load a pinned model first");
    if (g.features.size_bytes() >
        static_cast<size_t>(runtime_.config().max_input_bytes))
      throw ResourceError("Input too large");
    return {g.modality, n->metadata(),
            n->predict(g.features, g.quality, g.timestamp_us)};
  }
  multimodal::Estimate
  analyze_multimodal(std::span<const Observation> rows,
                     const multimodal::Options &opts = {}) const {
    ready();
    return multimodal::analyze(rows, opts);
  }
  multimodal::Session
  create_stream_session(multimodal::Options opts = {}) const {
    ready();
    opts.timeout_ms = std::min(opts.timeout_ms, runtime_.config().timeout_ms);
    return multimodal::Session(opts);
  }
  std::vector<BatchItem>
  batch(std::span<const Grid> rows, std::stop_token stop = {},
        const std::function<void(size_t)> &progress = {}) const {
    ready();
    if (rows.size() > 256)
      throw ResourceError("Split batch");
    std::vector<BatchItem> result;
    auto deadline = std::chrono::steady_clock::now() +
                    std::chrono::milliseconds(runtime_.config().timeout_ms);
    for (auto &g : rows) {
      if (stop.stop_requested() || std::chrono::steady_clock::now() >= deadline)
        throw ResourceError("Batch interrupted");
      auto i = result.size();
      try {
        result.push_back({i, analyze(g), {}});
      } catch (const ERSError &e) {
        result.push_back({i, {}, e.code});
      }
      if (progress)
        progress(i + 1);
    }
    return result;
  }
};
} // namespace eon::ers
