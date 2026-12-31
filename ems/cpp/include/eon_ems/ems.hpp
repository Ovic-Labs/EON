#pragma once
#include "contracts.hpp"
#include <cstddef>
#include <span>
#include <variant>

namespace eon::ems {
struct Authorization {
  std::string session_id;
  std::string interaction_id;
  bool authorized{};
  bool consent{};
};
using Bytes = std::span<const std::byte>;
using Adapted = std::variant<Event, Error>;

class ERSAdapter {
public:
  virtual ~ERSAdapter() = default;
  [[nodiscard]] virtual Adapted adapt(Bytes response, const Context& context,
                                      const Authorization& grant) const = 0;
};
class Engine {
public:
  virtual ~Engine() = default;
  [[nodiscard]] virtual Health health() const = 0;
  [[nodiscard]] virtual Result ingest(Bytes response, const Context& context,
                                      const Authorization& grant) = 0;
};
} // namespace eon::ems
