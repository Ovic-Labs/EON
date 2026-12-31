#include <cstdlib>
#include <eon_ems/client.hpp>
#include <iostream>
using namespace eon::ems::http;
int main(int argc, char **argv) {
  if (argc != 3 || !std::getenv("EMS_TOKEN"))
    return 2;
  try {
    Client client({std::stoi(argv[1]), std::getenv("EMS_TOKEN"),
                   std::getenv("EMS_TLS") != nullptr,
                   std::getenv("EMS_SHORT") ? 1 : 5000});
    if (client.health().data.at("storage") != "AVAILABLE")
      return 3;
    auto m = client.get_memory(argv[2]);
    if (client.list({1}).data.at("memories").empty())
      return 4;
    for (auto op : {Op::get_context, Op::get_memory_associations,
                    Op::get_memory_conflicts})
      client.call(op, {{"memory_id", m.memory_id}});
    client.call(Op::get_memories_by_time_window);
    client.call(Op::get_detected_patterns);
    client.call(Op::rank_relevant_memories);
    for (auto &ep : m.record.at("episode_ids"))
      client.call(Op::get_episode, {{"episode_id", ep}});
    std::cout << m.memory_id << " " << m.source_event_id;
    return 0;
  } catch (const Error &e) {
    std::cerr << e.what();
    return 1;
  }
}
