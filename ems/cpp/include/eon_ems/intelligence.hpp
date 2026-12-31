#pragma once
#include "memory.hpp"
#include <map>
#include <functional>
namespace eon::ems::intelligence {
enum class Association { CANDIDATE, ACTIVE, REJECTED, SUPERSEDED, INVALIDATED };
enum class Operation {
  compare_memory_timestamps, get_temporal_relationship, reconstruct_event_sequence,
  get_memories_by_time_window, analyze_temporal_patterns, compare_memory_context,
  get_contextual_associations, calculate_context_relevance, reconstruct_context,
  find_association_candidates, create_memory_association, get_memory_associations,
  update_association_status, detect_observation_patterns, get_detected_patterns,
  get_pattern_evidence, recalculate_pattern, rank_relevant_memories, explain_memory_ranking,
  detect_memory_conflicts, get_memory_conflicts, resolve_memory_conflict,
  calculate_memory_relevance, evaluate_memory_decay, find_consolidation_candidates,
  get_consolidation_history, history
};
inline std::string wire(Operation op) {
  static const std::vector<std::string> names{
    "compare_memory_timestamps","get_temporal_relationship","reconstruct_event_sequence",
    "get_memories_by_time_window","analyze_temporal_patterns","compare_memory_context",
    "get_contextual_associations","calculate_context_relevance","reconstruct_context",
    "find_association_candidates","create_memory_association","get_memory_associations",
    "update_association_status","detect_observation_patterns","get_detected_patterns",
    "get_pattern_evidence","recalculate_pattern","rank_relevant_memories","explain_memory_ranking",
    "detect_memory_conflicts","get_memory_conflicts","resolve_memory_conflict",
    "calculate_memory_relevance","evaluate_memory_decay","find_consolidation_candidates",
    "get_consolidation_history","history"};
  return names.at(static_cast<unsigned>(op));
}
using Parameter=std::variant<int,bool,std::string,std::vector<std::string>,std::map<std::string,std::string>>;
struct Request {
  Operation op;
  std::map<std::string,Parameter> params;
  template<class Visitor> void fields(Visitor visit) const {
    visit("version",std::string{"intelligence-1"});
    visit("op",wire(op));
    visit("params",params);
  }
};
struct RankedMemory {
  std::string memory_id, source_event_id, occurred, uncertainty, algorithm_version;
  unsigned position;
  std::optional<double> score;
  std::map<std::string,std::optional<double>> contributions;
  std::vector<std::string> qualifications;
};
inline Request rank(int limit=25,int offset=0) {
  if (limit<1 || limit>100 || offset<0) throw std::invalid_argument("INVALID_REQUEST");
  return {Operation::rank_relevant_memories,{{"limit",limit},{"offset",offset}}};
}
// Host supplies the authenticated transport and JSON codec.
using RankTransport=std::function<memory::Reply<std::vector<RankedMemory>>(const Request&)>;
inline auto retrieve(const RankTransport& host,int limit=25,int offset=0) {
  auto reply=host(rank(limit,offset));
  if(auto* rows=std::get_if<std::vector<RankedMemory>>(&reply.result)) {
    for (const auto& row:*rows) {
      if(row.algorithm_version!="intelligence-1" || row.position!=static_cast<unsigned>(++offset)
          || (row.score && !(*row.score>=0 && *row.score<=1)))
        throw std::invalid_argument("INVALID_RESPONSE");
    }
  }
  return reply;
}
} // namespace eon::ems::intelligence
