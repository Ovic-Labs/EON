#pragma once
#include "sdk.hpp"
#include <locale>
namespace eon::ers {
namespace wire {
inline void number(std::ostream &s, const std::optional<double> &v) {
  if (!v) {
    s << "null";
    return;
  }
  multimodal::require(std::isfinite(*v) && *v >= 0 && *v <= 1.000000001);
  s << *v;
}
inline void vector(std::ostream &s, std::span<const double> v) {
  s << "[";
  bool comma = false;
  for (auto x : v) {
    if (comma)
      s << ",";
    number(s, x);
    comma = true;
  }
  s << "]";
}
inline void token(std::ostream &s, const std::string &v) {
  multimodal::require(!v.empty() && v.size() <= 64 &&
                      detail::valid_name(v, false));
  s << '"' << v << '"';
}
inline void record(std::ostream &s, const Observation &o) {
  multimodal::normalize(o);
  const auto &r = o.result;
  const auto &m = o.identity;
  s << R"({"schema_version":"1.0.0","modality":")"
    << (o.kind == Kind::video ? "video" : m.modality) << R"(","status":")"
    << (r.label_id ? "success" : "abstained") << R"(","prediction":)";
  if (r.label_id)
    s << R"({"label_id":")" << *r.label_id << "\"}";
  else
    s << "null";
  s << R"(,"confidence":)";
  number(s, r.confidence);
  s << R"(,"uncertainty":{"status":")" << r.status
    << R"(","calibration":"experimental_temperature","entropy":)";
  number(s, r.entropy);
  s << R"(},"model":{"model_id":")" << m.model_id << R"(","model_version":")"
    << m.model_version << R"(","stage":"TRAINED"},"timestamp_us":)"
    << r.timestamp_us << R"(,"input_quality":)" << r.input_quality
    << R"(,"frame_index":null,"end_us":null,"metadata":{"scope":"synthetic","taxonomy_version":"1.0.0","sha256":")"
    << m.sha256 << R"(","labels":[")" << m.labels[0] << R"(",")" << m.labels[1]
    << R"(",")" << m.labels[2] << R"("],"probabilities":)";
  vector(s, r.probabilities);
  s << "}}";
}
} // namespace wire
inline std::string to_json(const multimodal::Estimate &e) {
  multimodal::require(e.schema_version == "1.0" && !e.probabilities_validated);
  std::ostringstream s;
  s.imbue(std::locale::classic());
  s << std::setprecision(17);
  s << R"({"schema_version":"1.0.0","decision":{"schema_version":"1.0","probabilities_validated":false,"status":)";
  wire::token(s, e.status);
  s << R"(,"category":)";
  wire::token(s, e.category);
  s << R"(,"conflict":)";
  wire::token(s, e.conflict);
  s << R"(,"strategy":)";
  wire::token(s, e.strategy);
  s << R"(,"distance":)";
  wire::number(s, e.distance);
  s << R"(,"weights":)";
  wire::vector(s, e.weights);
  s << R"(,"scores":)";
  if (e.scores)
    wire::vector(s, *e.scores);
  else
    s << "[]";
  s << R"(},"evidence":[)";
  size_t count = 0;
  for (const auto &ch : e.modalities)
    for (const auto &o : ch.evidence) {
      multimodal::require(count < 1026);
      if (count++)
        s << ",";
      wire::record(s, o);
    }
  s << "]}";
  return s.str();
}
} // namespace eon::ers
