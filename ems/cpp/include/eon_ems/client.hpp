#pragma once
#include "operations.hpp"
#include <nlohmann/json.hpp>
#include <optional>
#include <stdexcept>
#include <string>
namespace eon::ems::http {
using Json = nlohmann::json;
struct Config {
  int port;
  std::string token;
  bool tls = true;
  int timeout_ms = 10000;
};
struct Error : std::runtime_error {
  unsigned status;
  std::string request_id;
  explicit Error(const std::string &code, unsigned http = 0,
                 std::string id = {})
      : std::runtime_error(code), status(http), request_id(std::move(id)) {}
};
struct Reply {
  std::string request_id, timestamp;
  double elapsed_ms;
  Json data;
};
struct Memory {
  std::string memory_id, source_event_id, observation_category, memory_status;
  unsigned version;
  Json record;
};
struct Query {
  unsigned limit = 25;
  std::optional<std::string> cursor;
};
class Client {
  Config config;

public:
  explicit Client(Config cfg);
  Reply call(Op op, const Json &args = Json::object()) const;
  Reply health() const { return call(Op::health); }
  Memory get_memory(const std::string &id) const;
  Reply list(const Query &query = {}) const;
};
} // namespace eon::ems::http
