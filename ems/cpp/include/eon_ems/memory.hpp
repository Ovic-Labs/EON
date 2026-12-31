#pragma once
#include "storage.hpp"

namespace eon::ems::memory {
// Consumer projection. The host codec maps the full Event using contracts.hpp.
enum class Status { ACTIVE, ARCHIVED };
struct Record {
  std::string memory_id, memory_schema_version, observation_category;
  Status memory_status;
  unsigned version;
  Event evidence;
  std::optional<double> importance_score;
  std::string importance_score_version, eligibility_policy_version;
};
template<class T> struct Reply {
  std::string trace_id, timestamp, status;
  double latency_ms;
  storage::Outcome<T> result;
};
struct Get {
  std::string id;
  template<class F> void fields(F visit) const {
    if (id.size()!=32 || id.find_first_not_of("0123456789abcdef")!=std::string::npos)
      throw std::invalid_argument("INVALID_REQUEST");
    visit("version",std::string{"memory-1"});
    visit("op",std::string{"get"});
    visit("id",id);
  }
};
template<class Transport> Reply<Record> get(Transport&& host,const Get& request) {
  request.fields([](auto,const auto&){});
  auto reply=host(request);
  if (auto* record=std::get_if<Record>(&reply.result)) {
    if(record->memory_id!=request.id || record->memory_schema_version!="1.0.0" || !record->version)
      throw std::invalid_argument("INVALID_RESPONSE");
  }
  return reply;
}
} // namespace eon::ems::memory
