#pragma once
#include <algorithm>
#include <array>
#include <charconv>
#include <cstdio>
#include <cstdlib>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>

namespace eon::ers {
inline constexpr std::string_view version = "0.6.1", schema_version = "1.0.0";
enum class State {
  UNINITIALIZED,
  INITIALIZING,
  READY,
  RUNNING,
  STOPPING,
  STOPPED,
  FAILED
};
inline constexpr std::array state_names{
    "UNINITIALIZED", "INITIALIZING", "READY", "RUNNING",
    "STOPPING",      "STOPPED",      "FAILED"};
class ERSError : public std::runtime_error {
public:
  const std::string code, category;

protected:
  ERSError(const char *c, const char *name, const char *msg)
      : std::runtime_error(msg), code(c), category(name) {}
};
class InvalidInputError final : public ERSError {
public:
  explicit InvalidInputError(const char *msg)
      : ERSError("ERS_001", "InvalidInputError", msg) {}
};
class ConfigurationError final : public ERSError {
public:
  explicit ConfigurationError(const char *msg)
      : ERSError("ERS_002", "ConfigurationError", msg) {}
};
class InitializationError final : public ERSError {
public:
  explicit InitializationError(const char *msg)
      : ERSError("ERS_003", "InitializationError", msg) {}
};
class ResourceError final : public ERSError {
public:
  explicit ResourceError(const char *msg)
      : ERSError("ERS_004", "ResourceError", msg) {}
};
class ModelUnavailableError final : public ERSError {
public:
  explicit ModelUnavailableError(const char *msg)
      : ERSError("ERS_005", "ModelUnavailableError", msg) {}
};
class UnsupportedOperationError final : public ERSError {
public:
  explicit UnsupportedOperationError(const char *msg)
      : ERSError("ERS_006", "UnsupportedOperationError", msg) {}
};
class RuntimeError final : public ERSError {
public:
  explicit RuntimeError(const char *msg)
      : ERSError("ERS_007", "RuntimeError", msg) {}
};
class InternalError final : public ERSError {
public:
  explicit InternalError(const char *msg)
      : ERSError("ERS_008", "InternalError", msg) {}
};
// Unset fields inherit environment and profile values.
struct ERSConfig {
  std::optional<std::string> device;
  std::optional<std::string> processing_mode;
  std::optional<std::string> model_id;
  std::optional<std::string> model_directory;
  std::optional<std::string> log_level;
  std::optional<int> thread_count;
  std::optional<int> memory_limit_mb;
  std::optional<int> timeout_ms;
  std::optional<int> max_input_bytes;
  std::optional<bool> retain_inputs;
  std::optional<bool> api_enabled;
};
struct Settings {
  std::string device = "cpu";
  std::string processing_mode = "sync";
  std::string model_id = "";
  std::string model_directory = "";
  std::string log_level = "WARNING";
  int thread_count = 1;
  int memory_limit_mb = 512;
  int timeout_ms = 30000;
  int max_input_bytes = 16777216;
  bool retain_inputs = false;
  bool api_enabled = false;
};
namespace detail {
inline constexpr std::array<std::string_view, 5> levels{
    "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"};
inline int parse(std::string_view raw, int) {
  int result = 0;
  auto end = raw.data() + raw.size();
  auto [ptr, err] = std::from_chars(raw.data(), end, result);
  if (err != std::errc{} || ptr != end || result <= 0 || raw.front() == '0')
    throw ConfigurationError("Use positive decimal integers");
  return result;
}
inline bool parse(std::string_view raw, bool) {
  if (raw != "false")
    throw ConfigurationError("Keep disabled options false");
  return false;
}
inline std::string parse(std::string_view raw, const std::string &) {
  return std::string(raw);
}
template <typename T>
T read(const std::optional<T> &option, const char *key, const T &fallback) {
  if (option)
    return *option;
  if (auto raw = std::getenv(key))
    return parse(raw, fallback);
  return fallback;
}
inline bool valid_name(const std::string &name, bool path) {
  if (name.empty())
    return true;
  if (path && (name.front() == '/' || name.back() == '/' ||
               name.find("//") != std::string::npos))
    return false;
  return std::all_of(name.begin(), name.end(), [path](char c) {
    return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') ||
           (c >= '0' && c <= '9') || c == '_' || c == '-' || (path && c == '/');
  });
}
} // namespace detail
inline Settings resolve(const ERSConfig &options = {}) {
  Settings cfg;
  if (auto value = std::getenv("ERS_PROFILE")) {
    std::string_view profile(value);
    if (profile == "testing") {
      cfg.log_level = "ERROR";
      cfg.timeout_ms = 1000;
    } else if (profile == "development")
      cfg.log_level = "DEBUG";
    else if (profile != "default")
      throw ConfigurationError("Check ERS_PROFILE");
  }
  cfg.device = detail::read(options.device, "ERS_DEVICE", cfg.device);
  cfg.processing_mode = detail::read(
      options.processing_mode, "ERS_PROCESSING_MODE", cfg.processing_mode);
  cfg.model_id = detail::read(options.model_id, "ERS_MODEL_ID", cfg.model_id);
  cfg.model_directory = detail::read(
      options.model_directory, "ERS_MODEL_DIRECTORY", cfg.model_directory);
  cfg.log_level =
      detail::read(options.log_level, "ERS_LOG_LEVEL", cfg.log_level);
  cfg.thread_count =
      detail::read(options.thread_count, "ERS_THREAD_COUNT", cfg.thread_count);
  cfg.memory_limit_mb = detail::read(
      options.memory_limit_mb, "ERS_MEMORY_LIMIT_MB", cfg.memory_limit_mb);
  cfg.timeout_ms =
      detail::read(options.timeout_ms, "ERS_TIMEOUT_MS", cfg.timeout_ms);
  cfg.max_input_bytes = detail::read(
      options.max_input_bytes, "ERS_MAX_INPUT_BYTES", cfg.max_input_bytes);
  cfg.retain_inputs = detail::read(options.retain_inputs, "ERS_RETAIN_INPUTS",
                                   cfg.retain_inputs);
  cfg.api_enabled =
      detail::read(options.api_enabled, "ERS_API_ENABLED", cfg.api_enabled);
  if (cfg.device != "cpu" || cfg.processing_mode != "sync" ||
      cfg.retain_inputs || cfg.api_enabled ||
      std::find(detail::levels.begin(), detail::levels.end(), cfg.log_level) ==
          detail::levels.end() ||
      cfg.model_id.size() > 64 || !detail::valid_name(cfg.model_id, false) ||
      cfg.model_directory.size() > 240 ||
      !detail::valid_name(cfg.model_directory, true) || cfg.thread_count < 1 ||
      cfg.thread_count > 256 || cfg.memory_limit_mb < 64 ||
      cfg.memory_limit_mb > 65536 || cfg.timeout_ms < 1 ||
      cfg.timeout_ms > 600000 || cfg.max_input_bytes < 1 ||
      cfg.max_input_bytes > 67108864)
    throw ConfigurationError(
        "Check settings against the v1 configuration schema");
  return cfg;
}

class ERS final {
  const Settings settings_;
  State state_ = State::UNINITIALIZED;
  void transition(State next, int severity = 1) noexcept {
    state_ = next;
    auto threshold = std::find(detail::levels.begin(), detail::levels.end(),
                               settings_.log_level);
    if (detail::levels.begin() + severity >= threshold)
      std::fprintf(stderr,
                   "{\"level\":\"%s\",\"event\":\"lifecycle\",\"state\":\"%s\","
                   "\"device\":\"cpu\"}\n",
                   detail::levels[severity].data(),
                   state_names[static_cast<unsigned>(next)]);
  }

public:
  explicit ERS(const ERSConfig &options = {}, bool auto_start = true)
      : settings_(resolve(options)) {
    if (auto_start)
      initialize();
  }
  ERS(const ERS &) = delete;
  ERS &operator=(const ERS &) = delete;
  ~ERS() { close(); }
  [[nodiscard]] State state() const noexcept { return state_; }
  [[nodiscard]] const Settings &config() const noexcept { return settings_; }
  void initialize() {
    if (state_ != State::UNINITIALIZED)
      throw RuntimeError("Initialize a fresh instance");
    transition(State::INITIALIZING, 0);
    transition(State::READY);
  }
  void close() noexcept {
    if (state_ == State::READY)
      transition(State::STOPPING, 0);
    if (state_ != State::STOPPED)
      transition(State::STOPPED);
  }
  [[noreturn]] void recognize(std::string_view) const {
    throw UnsupportedOperationError("Recognition requires a future backend");
  }
};
} // namespace eon::ers
